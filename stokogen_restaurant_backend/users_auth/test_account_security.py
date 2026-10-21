import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from users_auth.models import BusinessModel, User

PASSWORD = "Str0ng-Pass!2026"
NEW_PASSWORD = "An0ther-Pass!2026"


class AccountSecurityAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="owner@example.com", email="owner@example.com", password=PASSWORD,
                                             role=User.Role.BUSINESS_ADMIN)
        self.business = BusinessModel.objects.create(owner=self.user, name="Restaurant")
        self.branch = BranchModel.objects.create(name="Main", business=self.business)

    def login(self, email="owner@example.com", password=PASSWORD):
        response = self.client.post("/api/auth/login/", {"email": email, "password": password}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data

    def authed(self, access):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def refresh(self, refresh):
        self.client.credentials()
        return self.client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")

    def test_temporary_password_must_be_changed_first(self):
        registered = self.client.post("/api/auth/register/business-admin/", {
            "email": "new@example.com", "business_name": "New Place", "contact_person": "Owner",
            "business_address": "Road 1", "business_phone_number": "01700000009", "business_email": "place@example.com",
        }, format="json")
        self.assertEqual(registered.status_code, status.HTTP_201_CREATED, registered.data)
        self.assertTrue(registered.data["user"]["must_change_password"])

        login = self.login("new@example.com", "12345678")
        self.assertTrue(login["user"]["must_change_password"])
        self.authed(login["tokens"]["access"])
        blocked = self.client.get("/api/branches/")
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(blocked.data["detail"].code, "password_change_required")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, status.HTTP_200_OK)

        weak = self.client.post("/api/auth/change-password/", {
            "old_password": "12345678", "new_password": "password", "new_password_confirm": "password",
        }, format="json")
        self.assertIn("new_password", weak.data)
        changed = self.client.post("/api/auth/change-password/", {
            "old_password": "12345678", "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)
        self.assertFalse(changed.data["user"]["must_change_password"])
        self.authed(changed.data["tokens"]["access"])
        self.assertEqual(self.client.get("/api/branches/").status_code, status.HTTP_200_OK)

    def test_change_password_signs_out_old_sessions(self):
        old = self.login()["tokens"]
        self.authed(old["access"])
        wrong = self.client.post("/api/auth/change-password/", {
            "old_password": "wrong", "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertIn("old_password", wrong.data)
        mismatch = self.client.post("/api/auth/change-password/", {
            "old_password": PASSWORD, "new_password": NEW_PASSWORD, "new_password_confirm": "different",
        }, format="json")
        self.assertIn("new_password_confirm", mismatch.data)

        self.user.password_changed_at = timezone.now() + timedelta(seconds=1)
        self.user.save(update_fields=("password_changed_at",))
        self.assertEqual(self.client.get("/api/branches/").status_code, status.HTTP_401_UNAUTHORIZED)
        self.user.password_changed_at = None
        self.user.save(update_fields=("password_changed_at",))

        changed = self.client.post("/api/auth/change-password/", {
            "old_password": PASSWORD, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)
        self.assertEqual(self.refresh(old["refresh"]).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.refresh(changed.data["tokens"]["refresh"]).status_code, status.HTTP_200_OK)
        self.login(password=NEW_PASSWORD)

    def test_logout_blacklists_refresh_token(self):
        tokens = self.login()["tokens"]
        User.objects.create_user(username="other@example.com", email="other@example.com", password=PASSWORD)
        other_tokens = self.login("other@example.com")["tokens"]
        self.authed(tokens["access"])
        self.assertIn("refresh", self.client.post("/api/auth/logout/", {"refresh": "bad"}, format="json").data)
        self.assertIn("refresh", self.client.post("/api/auth/logout/", {"refresh": other_tokens["refresh"]}, format="json").data)
        response = self.client.post("/api/auth/logout/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.refresh(other_tokens["refresh"]).status_code, status.HTTP_200_OK)

    def test_password_reset_flow(self):
        unknown = self.client.post("/api/auth/password-reset/", {"email": "nobody@example.com"}, format="json")
        known = self.client.post("/api/auth/password-reset/", {"email": "OWNER@example.com"}, format="json")
        self.assertEqual(unknown.status_code, status.HTTP_200_OK)
        self.assertEqual(unknown.data, known.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["owner@example.com"])
        link = re.search(r"https?://\S+", mail.outbox[0].body).group(0)
        params = {key: value[0] for key, value in parse_qs(urlparse(link).query).items()}

        payload = {"uid": params["uid"], "token": "bad-token", "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD}
        self.assertIn("token", self.client.post("/api/auth/password-reset/confirm/", payload, format="json").data)
        self.assertIn("token", self.client.post("/api/auth/password-reset/confirm/", dict(payload, uid="xx"), format="json").data)
        payload["token"] = params["token"]
        response = self.client.post("/api/auth/password-reset/confirm/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.login(password=NEW_PASSWORD)
        self.assertEqual(self.client.post("/api/auth/password-reset/confirm/", payload, format="json").status_code, 400)

    def test_password_reset_is_rate_limited(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/api/auth/password-reset/", {"email": "owner@example.com"}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/password-reset/", {"email": "owner@example.com"}).status_code, 429)

    def test_new_staff_get_temporary_password_flag(self):
        self.authed(self.login()["tokens"]["access"])
        response = self.client.post("/api/staff/", {
            "full_name": "Waiter", "email": "waiter@example.com", "join_date": "2026-10-21",
            "role": "WAITER", "branch_id": str(self.branch.pk),
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(User.objects.get(email="waiter@example.com").must_change_password)
