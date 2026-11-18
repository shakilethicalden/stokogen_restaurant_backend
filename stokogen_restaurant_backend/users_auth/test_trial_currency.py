from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from users_auth.models import BusinessModel, PlanModel, SubscriptionModel, User
from users_auth.serializers import get_tokens_for_user


class FreeTrialTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trial_plan = PlanModel.objects.create(name="Trail", price="0.00", plan_order_id=1)
        cls.paid_plan = PlanModel.objects.create(name="Business", price="50.00", plan_order_id=2)
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", password="Str0ng-Pass!26",
                                             role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)

    def setUp(self):
        self.business = BusinessModel.objects.create(owner=self.owner, name="Restaurant", time_zone="Asia/Dhaka")
        self.branch = BranchModel.objects.create(name="Main", business=self.business)
        self.url = f"/api/businesses/{self.business.pk}/grant-trial/"
        self.auth(self.super_admin)

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user)['access']}")

    def grant(self, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, {"plan_id": str(self.trial_plan.pk), **data}, format="json")

    def state(self):
        self.auth(self.owner)
        return self.client.get("/api/auth/me/").data["user"]["subscription"]

    def test_super_admin_grants_trial(self):
        response = self.grant(days=7)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        trial = response.data["data"]["trial"]
        self.assertEqual((trial["is_trial"], trial["final_price"], trial["granted_by"]["email"]), (True, "0.00", "super@example.com"))
        ends = parse_datetime(trial["end_date"])
        self.assertAlmostEqual((ends - timezone.now()).total_seconds(), timedelta(days=7).total_seconds(), delta=60)
        self.assertEqual(mail.outbox[-1].to, ["owner@example.com"])
        self.assertIn("free Trail trial", mail.outbox[-1].subject)
        html, mimetype = mail.outbox[-1].alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("cid:stokogen-logo", html)
        self.assertIn("7 days", html)
        raw = mail.outbox[-1].message()
        related = next(part for part in raw.walk() if part.get_content_type() == "multipart/related")
        logo = next(part for part in related.iter_parts() if part.get_content_type() == "image/png")
        self.assertEqual(logo["Content-ID"], "<stokogen-logo>")

        state = self.state()
        self.assertEqual((state["status"], state["is_trial"], state["read_only"]), ("active", True, False))
        self.assertEqual(self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "T1", "capacity": 2},
                                          format="json").status_code, status.HTTP_201_CREATED)

    def test_default_and_maximum_days(self):
        trial = self.grant().data["data"]["trial"]
        days = (parse_datetime(trial["end_date"]) - timezone.now()).days
        self.assertIn(days, (13, 14))
        self.assertIn("at most 90 days", str(self.grant(days=91).data))
        self.assertIn("days", self.grant(days=0).data)

    def test_only_super_admin(self):
        self.auth(self.owner)
        self.assertEqual(self.grant().status_code, status.HTTP_403_FORBIDDEN)

    def test_trial_ends_without_grace(self):
        self.grant(days=3)
        subscription = SubscriptionModel.objects.get(is_trial=True)
        subscription.end_date = timezone.now() - timedelta(minutes=1)
        subscription.save()
        state = self.state()
        self.assertEqual((state["status"], state["read_only"]), ("expired", True))
        self.assertEqual(self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "T2", "capacity": 2},
                                          format="json").status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.auth(self.super_admin)
        ids = [row["id"] for row in self.client.get("/api/businesses/?subscription_status=expired").data["data"]]
        self.assertIn(str(self.business.pk), ids)
        self.assertEqual(self.client.get("/api/businesses/?subscription_status=grace").data["count"], 0)

    def test_paid_subscription_blocks_trial_and_trial_converts_to_paid(self):
        self.grant(days=5)
        changed = self.client.post(f"/api/businesses/{self.business.pk}/change-subscription/", {"plan_id": str(self.paid_plan.pk)}, format="json")
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)
        self.assertFalse(changed.data["data"]["new_subscription"]["is_trial"])
        self.assertFalse(SubscriptionModel.objects.get(is_trial=True).is_active)
        self.assertIn("active paid subscription", str(self.grant().data))

    def test_new_trial_replaces_running_trial(self):
        self.grant(days=5)
        self.grant(days=30)
        self.assertEqual(SubscriptionModel.objects.filter(is_active=True).count(), 1)
        old = SubscriptionModel.objects.filter(is_trial=True, is_active=False).get()
        self.assertLessEqual(old.end_date, timezone.now())

    def test_trial_reminder_email(self):
        self.grant(days=3)
        out = StringIO()
        call_command("send_subscription_reminders", "--dry-run", "--any-hour", stdout=out)
        self.assertIn("Your free trial ends in 3 days", out.getvalue())

    def test_any_plan_can_be_granted_as_trial(self):
        response = self.client.post(self.url, {"plan_id": str(self.paid_plan.pk), "days": 15}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual((response.data["data"]["trial"]["is_trial"], response.data["data"]["trial"]["final_price"]), (True, "0.00"))

    def test_trail_plan_cannot_be_bought(self):
        response = self.client.post(f"/api/businesses/{self.business.pk}/change-subscription/", {"plan_id": str(self.trial_plan.pk)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("plan_id", response.data)
        self.assertFalse(SubscriptionModel.objects.exists())

    def test_trail_plan_cannot_be_picked_at_registration(self):
        self.client.credentials()
        payload = {"email": "new@example.com", "business_name": "New", "contact_person": "Owner", "business_address": "Road",
                   "business_phone_number": "0180", "business_email": "new-biz@example.com", "currency": "usd",
                   "plan_id": str(self.trial_plan.pk)}
        response = self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("plan_id", response.data)
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    def test_trail_plan_hidden_from_plan_list_except_for_super_admin(self):
        def names():
            return [plan["name"] for plan in self.client.get("/api/plans/").data["data"]]
        self.assertIn("Trail", names())
        self.auth(self.owner)
        self.assertNotIn("Trail", names())
        self.assertIn("Business", names())
        self.assertEqual(self.client.get(f"/api/plans/{self.trial_plan.pk}/").status_code, status.HTTP_200_OK)


class CurrencyTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        self.business = BusinessModel.objects.create(owner=self.owner, name="Restaurant", email="r@example.com", phone_number="0170")
        self.client.force_authenticate(self.owner)

    def test_currency_list_and_default(self):
        currencies = self.client.get("/api/currencies/").data["data"]
        self.assertIn({"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}, currencies)
        data = self.client.get("/api/businesses/me/").data["data"]
        self.assertEqual((data["currency"], data["currency_symbol"]), ("INR", "₹"))

    def test_update_and_validation(self):
        response = self.client.patch("/api/businesses/me/", {"currency": "bdt"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual((response.data["data"]["currency"], response.data["data"]["currency_symbol"]), ("BDT", "৳"))
        self.assertIn("currency", self.client.patch("/api/businesses/me/", {"currency": "XYZ"}, format="json").data)

    def test_registration_currency(self):
        self.client.force_authenticate(None)
        payload = {"email": "new@example.com", "business_name": "New", "contact_person": "Owner", "business_address": "Road",
                   "business_phone_number": "0180", "business_email": "new-biz@example.com", "currency": "eur"}
        response = self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["business"]["currency"], "EUR")
        payload.update(email="other@example.com", business_name="Other", business_phone_number="0190",
                       business_email="o@example.com", currency="EURO")
        self.assertIn("currency", self.client.post("/api/auth/register/business-admin/", payload, format="json").data)


class LegacyPasswordTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="old@example.com", email="old@example.com", password="12345678",
                                             role=User.Role.BUSINESS_ADMIN)
        BusinessModel.objects.create(owner=self.user, name="Old Place")

    def test_login_with_old_default_requires_change(self):
        login = self.client.post("/api/auth/login/", {"email": "old@example.com", "password": "12345678"}, format="json")
        self.assertEqual(login.status_code, status.HTTP_200_OK, login.data)
        self.assertTrue(login.data["user"]["must_change_password"])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['tokens']['access']}")
        self.assertEqual(self.client.get("/api/branches/").status_code, status.HTTP_403_FORBIDDEN)

    def test_command_flags_accounts(self):
        User.objects.create_user(username="safe@example.com", email="safe@example.com", password="Str0ng-Pass!26")
        out = StringIO()
        call_command("flag_default_passwords", "--dry-run", stdout=out)
        self.assertIn("old@example.com", out.getvalue())
        self.assertNotIn("safe@example.com", out.getvalue())
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        call_command("flag_default_passwords", stdout=StringIO())
        self.user.refresh_from_db()
        self.assertTrue(self.user.must_change_password)
