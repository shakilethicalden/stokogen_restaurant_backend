from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest import mock
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, PlanModel, SubscriptionModel, User
from users_auth.serializers import get_tokens_for_user


class SubscriptionExpiryTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.plan = PlanModel.objects.create(name="Starter", price="10.00", plan_order_id=1)
        cls.yearly = PlanModel.objects.create(name="Business", billing_cycle="yearly", price="100.00", plan_order_id=2)
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", password="Str0ng-Pass!26",
                                             role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        cls.waiter = User.objects.create_user(username="waiter@example.com", email="waiter@example.com", role=User.Role.WAITER)

    def setUp(self):
        self.subscription = SubscriptionModel.objects.create(user=self.owner, plan=self.plan, end_date=timezone.now() + timedelta(days=10))
        self.business = BusinessModel.objects.create(owner=self.owner, name="Restaurant", plan=self.plan, subscription=self.subscription)
        self.branch = BranchModel.objects.create(name="Main", business=self.business)
        StaffModel.objects.get_or_create(user=self.waiter, defaults=dict(
            business=self.business, branch=self.branch, full_name="Waiter", email="waiter@example.com",
            join_date="2026-01-01", role="WAITER",
        ))
        self.auth(self.owner)

    def auth(self, user):
        # Real JWT tokens, so requests go through the authentication class that checks the subscription.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user)['access']}")

    def end_in(self, **delta):
        self.subscription.end_date = timezone.now() + timedelta(**delta)
        self.subscription.save()

    def create_table(self, number="T1"):
        return self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": number, "capacity": 4}, format="json")

    def me(self):
        return self.client.get("/api/auth/me/").data["user"]["subscription"]

    def test_active_and_grace_keep_full_access(self):
        state = self.me()
        self.assertEqual((state["status"], state["days_left"], state["read_only"], state["plan_name"]), ("active", 9, False, "Starter"))
        self.assertEqual(self.create_table("T1").status_code, status.HTTP_201_CREATED)
        self.end_in(days=-1)
        self.assertEqual((self.me()["status"], self.me()["read_only"]), ("grace", False))
        self.assertEqual(self.create_table("T2").status_code, status.HTTP_201_CREATED)

    def test_expired_business_is_read_only(self):
        self.end_in(days=-5)
        self.assertEqual((self.me()["status"], self.me()["read_only"], self.me()["days_left"]), ("expired", True, 0))
        blocked = self.create_table()
        self.assertEqual(blocked.status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertEqual(blocked.data["detail"].code, "subscription_inactive")
        self.assertEqual(self.client.get("/api/tables/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post("/api/auth/change-password/request-otp/").status_code, status.HTTP_200_OK)

        self.auth(self.waiter)
        self.assertEqual(self.client.post("/api/customers/", {"branch_id": str(self.branch.pk), "full_name": "Guest"}, format="json").status_code,
                         status.HTTP_402_PAYMENT_REQUIRED)
        self.auth(self.super_admin)
        self.assertEqual(self.client.post("/api/plans/", {"name": "Enterprise", "price": "50.00", "plan_order_id": 9}, format="json").status_code,
                         status.HTTP_201_CREATED)

    def test_expired_user_can_log_in_and_out(self):
        self.end_in(days=-5)
        self.client.credentials()
        login = self.client.post("/api/auth/login/", {"email": "owner@example.com", "password": "Str0ng-Pass!26"}, format="json")
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertEqual(login.data["user"]["subscription"]["status"], "expired")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['tokens']['access']}")
        self.assertEqual(self.client.post("/api/auth/logout/", {"refresh": login.data["tokens"]["refresh"]}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/tables/", {}, format="json").status_code, status.HTTP_402_PAYMENT_REQUIRED)

    def test_suspended_inactive_and_missing_subscriptions(self):
        self.subscription.is_active = False
        self.subscription.save()
        self.assertEqual(self.me()["status"], "expired")
        self.assertEqual(self.create_table().status_code, status.HTTP_402_PAYMENT_REQUIRED)

        BusinessModel.objects.filter(pk=self.business.pk).update(is_active=False)
        suspended = self.create_table()
        self.assertEqual(suspended.status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertIn("suspended", str(suspended.data["detail"]))

        BusinessModel.objects.filter(pk=self.business.pk).update(is_active=True, subscription=None)
        self.assertEqual(self.me()["status"], "none")
        self.assertEqual(self.create_table().status_code, status.HTTP_201_CREATED)

    def test_early_renewal_keeps_remaining_days(self):
        old_end = self.subscription.end_date
        self.auth(self.super_admin)
        url = f"/api/businesses/{self.business.pk}/change-subscription/"
        renewed = self.client.post(url, {"plan_id": str(self.plan.pk)}, format="json").data["data"]
        self.assertEqual(parse_datetime(renewed["new_subscription"]["end_date"]), old_end + timedelta(days=30))
        self.subscription.refresh_from_db()
        self.assertEqual((self.subscription.is_active, self.subscription.end_date), (False, old_end))

        before = timezone.now()
        changed = self.client.post(url, {"plan_id": str(self.yearly.pk)}, format="json").data["data"]
        new_end = parse_datetime(changed["new_subscription"]["end_date"])
        self.assertTrue(before + timedelta(days=365) <= new_end <= timezone.now() + timedelta(days=365))
        self.assertLessEqual(parse_datetime(changed["previous_subscription"]["end_date"]), timezone.now())

    def test_super_admin_filters_businesses_by_status(self):
        self.end_in(days=-5)
        other_owner = User.objects.create_user(username="o2@example.com", email="o2@example.com", role=User.Role.BUSINESS_ADMIN)
        BusinessModel.objects.create(owner=other_owner, name="No Plan")
        self.auth(self.super_admin)
        expired = self.client.get("/api/businesses/?subscription_status=expired").data
        self.assertEqual([row["name"] for row in expired["data"]], ["Restaurant"])
        self.assertEqual(expired["data"][0]["subscription_status"], "expired")
        self.assertEqual([row["name"] for row in self.client.get("/api/businesses/?subscription_status=none").data["data"]], ["No Plan"])
        self.assertEqual(self.client.get("/api/businesses/?subscription_status=active").data["count"], 0)
        self.assertEqual(self.client.get("/api/businesses/?subscription_status=bad").status_code, status.HTTP_400_BAD_REQUEST)

    def test_reminder_command(self):
        owners = []
        for name, days in (("Seven", 7), ("Today", 0), ("Grace Over", -3), ("Five", 5)):
            owner = User.objects.create_user(username=f"{days}@example.com", email=f"{days}@example.com", role=User.Role.BUSINESS_ADMIN)
            subscription = SubscriptionModel.objects.create(user=owner, plan=self.plan, end_date=timezone.now() + timedelta(days=days))
            BusinessModel.objects.create(owner=owner, name=name, subscription=subscription)
            owners.append(owner.email)
        self.end_in(days=20)
        out = StringIO()
        call_command("send_subscription_reminders", "--dry-run", "--any-hour", stdout=out)
        self.assertIn("3 subscription reminder(s) found", out.getvalue())
        self.assertEqual(len(mail.outbox), 0)
        call_command("send_subscription_reminders", "--any-hour", stdout=StringIO())
        self.assertEqual(sorted(message.to[0] for message in mail.outbox), sorted(owners[:3]))
        subjects = {message.to[0]: message.subject for message in mail.outbox}
        self.assertIn("ends in 7 days", subjects["7@example.com"])
        self.assertIn("ends today", subjects["0@example.com"])
        self.assertIn("expired", subjects["-3@example.com"])

    def test_reminders_follow_each_business_time_zone(self):
        # 03:00 UTC is 09:00 in Dhaka (UTC+6) and 04:00 in London (UTC+1 in October).
        at_three_utc = datetime(2026, 10, 22, 3, 0, tzinfo=dt_timezone.utc)
        self.end_in(days=30)
        emails = {}
        for name, zone in (("Dhaka Cafe", "Asia/Dhaka"), ("London Cafe", "Europe/London")):
            owner = User.objects.create_user(username=name, email=f"{zone}@example.com", role=User.Role.BUSINESS_ADMIN)
            subscription = SubscriptionModel.objects.create(user=owner, plan=self.plan, end_date=at_three_utc + timedelta(days=3))
            BusinessModel.objects.create(owner=owner, name=name, time_zone=zone, subscription=subscription)
            emails[zone] = owner.email

        def run(at):
            with mock.patch("django.utils.timezone.now", return_value=at):
                call_command("send_subscription_reminders", stdout=StringIO())
            return [message.to[0] for message in mail.outbox]

        self.assertEqual(run(at_three_utc), [emails["Asia/Dhaka"]])
        self.assertEqual(run(at_three_utc), [emails["Asia/Dhaka"]], "Not sent twice on the same local day.")
        self.assertEqual(run(at_three_utc + timedelta(hours=5)), [emails["Asia/Dhaka"], emails["Europe/London"]])
