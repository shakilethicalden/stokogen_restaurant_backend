import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from users_auth.models import BusinessModel, PasswordOTPModel, User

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

    def last_otp(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)

    def wrong_otp(self):
        return "000000" if self.last_otp() != "000000" else "111111"

    def change_password(self, new_password=NEW_PASSWORD):
        """Run the logged-in OTP flow; returns the final response."""
        self.assertEqual(self.client.post("/api/auth/change-password/request-otp/").status_code, status.HTTP_200_OK)
        verified = self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.last_otp()}, format="json")
        self.assertEqual(verified.status_code, status.HTTP_200_OK, verified.data)
        return self.client.post("/api/auth/change-password/", {
            "verification_token": verified.data["verification_token"],
            "new_password": new_password, "new_password_confirm": new_password,
        }, format="json")

    def test_temporary_password_must_be_changed_first(self):
        with self.captureOnCommitCallbacks(execute=True):
            registered = self.client.post("/api/auth/register/business-admin/", {
                "email": "new@example.com", "business_name": "New Place", "contact_person": "Owner",
                "business_address": "Road 1", "business_phone_number": "01700000009", "business_email": "place@example.com",
            }, format="json")
        self.assertEqual(registered.status_code, status.HTTP_201_CREATED, registered.data)
        self.assertTrue(registered.data["user"]["must_change_password"])
        self.assertEqual(mail.outbox[-1].to, ["new@example.com"])
        self.assertIn("New Place", mail.outbox[-1].body)
        self.assertNotIn("12345678", mail.outbox[-1].body)

        login = self.login("new@example.com", re.search(r"Temporary password: (\S+)", mail.outbox[-1].body).group(1))
        self.assertTrue(login["user"]["must_change_password"])
        self.authed(login["tokens"]["access"])
        blocked = self.client.get("/api/branches/")
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(blocked.data["detail"].code, "password_change_required")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, status.HTTP_200_OK)

        changed = self.change_password()
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)
        self.assertEqual(mail.outbox[-1].to, ["new@example.com"])
        self.assertFalse(changed.data["user"]["must_change_password"])
        self.authed(changed.data["tokens"]["access"])
        self.assertEqual(self.client.get("/api/branches/").status_code, status.HTTP_200_OK)

    def test_change_password_otp_flow_and_session_sign_out(self):
        old = self.login()["tokens"]
        self.authed(old["access"])
        self.client.post("/api/auth/change-password/request-otp/")
        self.assertNotIn(self.last_otp(), PasswordOTPModel.objects.get().otp_hash)
        self.assertIn("otp", self.client.post("/api/auth/change-password/verify-otp/", {"otp": "12"}, format="json").data)
        self.assertIn("otp", self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.wrong_otp()}, format="json").data)
        self.assertIn("verification_token", self.client.post("/api/auth/change-password/", {
            "verification_token": "guess", "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json").data)

        verified = self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.last_otp()}, format="json")
        token = verified.data["verification_token"]
        weak = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": "password", "new_password_confirm": "password",
        }, format="json")
        self.assertIn("new_password", weak.data)
        same = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": PASSWORD, "new_password_confirm": PASSWORD,
        }, format="json")
        self.assertIn("new_password", same.data)
        changed = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)

        self.assertEqual(self.client.get("/api/branches/").status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.refresh(old["refresh"]).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.refresh(changed.data["tokens"]["refresh"]).status_code, status.HTTP_200_OK)
        self.authed(changed.data["tokens"]["access"])
        reused = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": "Third-Pass!2026", "new_password_confirm": "Third-Pass!2026",
        }, format="json")
        self.assertIn("verification_token", reused.data)
        self.login(password=NEW_PASSWORD)

    @override_settings(PASSWORD_OTP_MAX_ATTEMPTS=2)
    def test_otp_locks_after_max_attempts_and_new_request_replaces_it(self):
        self.authed(self.login()["tokens"]["access"])
        self.client.post("/api/auth/change-password/request-otp/")
        first_otp = self.last_otp()
        for _ in range(2):
            self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.wrong_otp()}, format="json")
        locked = self.client.post("/api/auth/change-password/verify-otp/", {"otp": first_otp}, format="json")
        self.assertEqual(locked.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.post("/api/auth/change-password/request-otp/")
        self.assertEqual(PasswordOTPModel.objects.count(), 1)
        verified = self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.last_otp()}, format="json")
        self.assertEqual(verified.status_code, status.HTTP_200_OK, verified.data)

    def test_expired_otp_and_token_are_rejected(self):
        self.authed(self.login()["tokens"]["access"])
        self.client.post("/api/auth/change-password/request-otp/")
        PasswordOTPModel.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIn("otp", self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.last_otp()}, format="json").data)

        self.client.post("/api/auth/change-password/request-otp/")
        token = self.client.post("/api/auth/change-password/verify-otp/", {"otp": self.last_otp()}, format="json").data["verification_token"]
        PasswordOTPModel.objects.update(verified_at=timezone.now() - timedelta(hours=1))
        expired = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertIn("verification_token", expired.data)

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

    def test_password_reset_otp_flow(self):
        unknown = self.client.post("/api/auth/password-reset/", {"email": "nobody@example.com"}, format="json")
        known = self.client.post("/api/auth/password-reset/", {"email": "OWNER@example.com"}, format="json")
        self.assertEqual(unknown.status_code, status.HTTP_200_OK)
        self.assertEqual(unknown.data, known.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["owner@example.com"])

        bad = self.client.post("/api/auth/password-reset/verify-otp/", {"email": "owner@example.com", "otp": self.wrong_otp()}, format="json")
        self.assertIn("otp", bad.data)
        nobody = self.client.post("/api/auth/password-reset/verify-otp/", {"email": "nobody@example.com", "otp": self.last_otp()}, format="json")
        self.assertEqual(nobody.data, bad.data)
        verified = self.client.post("/api/auth/password-reset/verify-otp/", {"email": "owner@example.com", "otp": self.last_otp()}, format="json")
        self.assertEqual(verified.status_code, status.HTTP_200_OK, verified.data)

        payload = {"email": "owner@example.com", "verification_token": verified.data["verification_token"],
                   "new_password": PASSWORD, "new_password_confirm": PASSWORD}
        guess = dict(payload, verification_token="guess")
        self.assertEqual(list(self.client.post("/api/auth/password-reset/confirm/", guess, format="json").data), ["verification_token"])
        self.assertIn("new_password", self.client.post("/api/auth/password-reset/confirm/", payload, format="json").data)
        payload.update(new_password=NEW_PASSWORD, new_password_confirm=NEW_PASSWORD)
        response = self.client.post("/api/auth/password-reset/confirm/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.login(password=NEW_PASSWORD)
        self.assertIn("verification_token", self.client.post("/api/auth/password-reset/confirm/", payload, format="json").data)

    def test_reset_token_cannot_be_used_for_change_password(self):
        self.client.post("/api/auth/password-reset/", {"email": "owner@example.com"}, format="json")
        token = self.client.post("/api/auth/password-reset/verify-otp/", {"email": "owner@example.com", "otp": self.last_otp()},
                                 format="json").data["verification_token"]
        self.authed(self.login()["tokens"]["access"])
        response = self.client.post("/api/auth/change-password/", {
            "verification_token": token, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD,
        }, format="json")
        self.assertIn("verification_token", response.data)

    def test_otp_requests_are_rate_limited(self):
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
