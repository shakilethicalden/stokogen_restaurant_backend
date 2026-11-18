import re

from django.core import mail
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from users_auth.models import BusinessModel, CouponModel, PlanLimitModel, PlanModel, SubscriptionModel, User


def emailed_password(message):
    return re.search(r"Temporary password: (\S+)", message.body).group(1)


def login_email(outbox):
    """The newest login-details email (a sign-up with a plan is followed by its invoice email)."""
    return [message for message in outbox if message.subject == "Your Stokogen account"][-1]


class UsersAuthAPITests(APITestCase):
    def setUp(self):
        self.super_admin = User.objects.create_user(
            username="superadmin",
            email="superadmin@example.com",
            password="StrongPass123",
            role=User.Role.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.plan = PlanModel.objects.create(
            name=PlanModel.PlanType.STARTER,
            billing_cycle=PlanModel.BillingCycle.MONTHLY,
            description="Starter monthly plan",
            price="29.99",
            plan_order_id=1,
        )
        self.limit = PlanLimitModel.objects.create(
            plan=self.plan,
            code="products",
            label="Products",
            limit_value=100,
        )
        self.coupon = CouponModel.objects.create(
            code="SAVE10",
            discount_type=CouponModel.DiscountType.PERCENTAGE,
            discount_value="10.00",
            is_active=True,
            created_by=self.super_admin,
        )
        self.business_admin = User.objects.create_user(
            username="businessadmin",
            email="businessadmin@example.com",
            password="StrongPass123",
            role=User.Role.BUSINESS_ADMIN,
        )
        self.subscription = SubscriptionModel.objects.create(
            user=self.business_admin,
            plan=self.plan,
            original_price=self.plan.price,
            final_price=self.plan.price,
        )
        self.business = BusinessModel.objects.create(
            owner=self.business_admin,
            name="Existing Restaurant",
            contact_person="Existing Owner",
            address="12 Market Road",
            phone_number="01700000000",
            email="existing@example.com",
            plan=self.plan,
            subscription=self.subscription,
        )

    def authenticate_as_super_admin(self):
        self.client.force_authenticate(user=self.super_admin)

    def authenticate_as_business_admin(self):
        self.client.force_authenticate(user=self.business_admin)

    def test_authentication_apis(self):
        payload = {"email": "secondadmin@example.com", "password": "StrongPass123", "password_confirm": "StrongPass123"}
        self.assertEqual(self.client.post("/api/auth/register/super-admin/", payload, format="json").status_code,
                         status.HTTP_401_UNAUTHORIZED, "Anonymous users cannot create super admins.")
        self.authenticate_as_business_admin()
        self.assertEqual(self.client.post("/api/auth/register/super-admin/", payload, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.authenticate_as_super_admin()
        super_register = self.client.post(
            "/api/auth/register/super-admin/",
            {
                "email": "secondadmin@example.com",
                "password": "StrongPass123",
                "password_confirm": "StrongPass123",
            },
            format="json",
        )
        self.assertEqual(super_register.status_code, status.HTTP_201_CREATED)
        self.assertEqual(super_register.data["user"]["role"], User.Role.SUPER_ADMIN)
        self.assertEqual(super_register.data["user"]["username"], "secondadmin@example.com")
        self.assertNotIn("tokens", super_register.data)
        self.client.force_authenticate(user=None)

        with self.captureOnCommitCallbacks(execute=True):
            business_register = self.client.post(
                "/api/auth/register/business-admin/",
                {
                    "email": "newbusinessadmin@example.com",
                    "business_name": "New Restaurant",
                    "contact_person": "New Owner",
                    "business_address": "42 Food Street",
                    "business_phone_number": "01700000001",
                    "business_email": "newrestaurant@example.com",
                    "business_website": "https://newrestaurant.example.com",
                    "plan_id": str(self.plan.id),
                    "coupon_code": self.coupon.code,
                },
                format="json",
            )
        self.assertEqual(business_register.status_code, status.HTTP_201_CREATED)
        self.assertEqual(business_register.data["user"]["role"], User.Role.BUSINESS_ADMIN)
        self.assertEqual(business_register.data["user"]["username"], "newbusinessadmin@example.com")
        self.assertEqual(business_register.data["business"]["name"], "New Restaurant")
        self.assertEqual(business_register.data["business"]["contact_person"], "New Owner")
        self.assertEqual(
            business_register.data["business"]["created_by"]["email"],
            "newbusinessadmin@example.com",
        )
        self.assertNotIn("subscription", business_register.data)
        self.assertNotIn("tokens", business_register.data)
        self.assertIsNotNone(business_register.data["business"]["subscription"]["start_date"])
        self.assertIsNotNone(business_register.data["business"]["subscription"]["end_date"])

        business_login = self.client.post(
            "/api/auth/login/",
            {"email": "newbusinessadmin@example.com", "password": emailed_password(login_email(mail.outbox))},
            format="json",
        )
        self.assertEqual(business_login.status_code, status.HTTP_200_OK)

        login = self.client.post(
            "/api/auth/login/",
            {"email": self.super_admin.email, "password": "StrongPass123"},
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn("refresh", login.data["tokens"])

        refresh = self.client.post(
            "/api/auth/token/refresh/",
            {"refresh": login.data["tokens"]["refresh"]},
            format="json",
        )
        self.assertEqual(refresh.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['tokens']['access']}")
        me = self.client.get("/api/auth/me/")
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data["user"]["email"], self.super_admin.email)
        self.client.credentials()

    def test_plan_apis(self):
        self.authenticate_as_super_admin()

        plan_list = self.client.get("/api/plans/")
        self.assertEqual(plan_list.status_code, status.HTTP_200_OK)

        plan_types = self.client.get("/api/plans/types/")
        self.assertEqual(plan_types.status_code, status.HTTP_200_OK)

        created = self.client.post(
            "/api/plans/",
            {
                "name": PlanModel.PlanType.BUSINESS,
                "billing_cycle": PlanModel.BillingCycle.MONTHLY,
                "description": "Business monthly plan",
                "price": "79.99",
                "plan_order_id": 2,
                "limits": [{"code": "staffs", "limit_value": 25}],
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        plan_id = created.data["data"]["id"]

        retrieved = self.client.get(f"/api/plans/{plan_id}/")
        self.assertEqual(retrieved.status_code, status.HTTP_200_OK)

        updated = self.client.patch(
            f"/api/plans/{plan_id}/",
            {"description": "Updated business plan"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)

        deleted = self.client.delete(f"/api/plans/{plan_id}/")
        self.assertEqual(deleted.status_code, status.HTTP_200_OK)

    def test_plan_limit_apis(self):
        self.authenticate_as_super_admin()

        limit_list = self.client.get(f"/api/plan-limits/?plan_id={self.plan.id}")
        self.assertEqual(limit_list.status_code, status.HTTP_200_OK)

        limit_types = self.client.get("/api/plan-limits/types/")
        self.assertEqual(limit_types.status_code, status.HTTP_200_OK)

        created = self.client.post(
            "/api/plan-limits/",
            {"plan_id": str(self.plan.id), "code": "staffs", "limit_value": 10},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        limit_id = created.data["data"]["id"]

        retrieved = self.client.get(f"/api/plan-limits/{limit_id}/")
        self.assertEqual(retrieved.status_code, status.HTTP_200_OK)

        updated = self.client.patch(
            f"/api/plan-limits/{limit_id}/",
            {"limit_value": 20},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)

        deleted = self.client.delete(f"/api/plan-limits/{limit_id}/")
        self.assertEqual(deleted.status_code, status.HTTP_200_OK)

    def test_coupon_apis(self):
        self.authenticate_as_super_admin()

        coupon_list = self.client.get("/api/coupons/")
        self.assertEqual(coupon_list.status_code, status.HTTP_200_OK)

        created = self.client.post(
            "/api/coupons/",
            {
                "code": "FLAT5",
                "description": "Five taka off",
                "discount_type": CouponModel.DiscountType.FIXED,
                "discount_value": "5.00",
                "plan_ids": [str(self.plan.id)],
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        coupon_id = created.data["data"]["id"]

        retrieved = self.client.get(f"/api/coupons/{coupon_id}/")
        self.assertEqual(retrieved.status_code, status.HTTP_200_OK)

        updated = self.client.patch(
            f"/api/coupons/{coupon_id}/",
            {"description": "Updated coupon"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)

        validated = self.client.post(
            "/api/coupons/validate/",
            {"code": "FLAT5", "plan_id": str(self.plan.id)},
            format="json",
        )
        self.assertEqual(validated.status_code, status.HTTP_200_OK)

        deleted = self.client.delete(f"/api/coupons/{coupon_id}/")
        self.assertEqual(deleted.status_code, status.HTTP_200_OK)

    def test_business_and_subscription_apis(self):
        self.authenticate_as_business_admin()

        business_list = self.client.get("/api/businesses/")
        self.assertEqual(business_list.status_code, status.HTTP_200_OK)
        self.assertEqual(business_list.data["count"], 1)

        business_detail = self.client.get(f"/api/businesses/{self.business.id}/")
        self.assertEqual(business_detail.status_code, status.HTTP_200_OK)

        subscription_list = self.client.get("/api/subscriptions/")
        self.assertEqual(subscription_list.status_code, status.HTTP_200_OK)

        subscription_detail = self.client.get(f"/api/subscriptions/{self.subscription.id}/")
        self.assertEqual(subscription_detail.status_code, status.HTTP_200_OK)

        current = self.client.get("/api/subscriptions/current/")
        self.assertEqual(current.status_code, status.HTTP_200_OK)

        billing_history = self.client.get("/api/subscriptions/billing-history/")
        self.assertEqual(billing_history.status_code, status.HTTP_200_OK)

        self.authenticate_as_super_admin()
        changed = self.client.post(
            f"/api/businesses/{self.business.id}/change-subscription/",
            {"plan_id": str(self.plan.id)},
            format="json",
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK)
        self.assertEqual(changed.data["data"]["business"]["id"], str(self.business.id))
        self.assertIsNotNone(changed.data["data"]["new_subscription"]["start_date"])
        self.assertIsNotNone(changed.data["data"]["new_subscription"]["end_date"])

    def test_business_admin_cannot_write_super_admin_resources(self):
        self.authenticate_as_business_admin()
        response = self.client.post(
            "/api/plans/",
            {
                "name": PlanModel.PlanType.ENTERPRISE,
                "billing_cycle": PlanModel.BillingCycle.MONTHLY,
                "description": "Enterprise plan",
                "price": "199.99",
                "plan_order_id": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_project_urlconf_is_loadable(self):
        self.assertEqual(reverse("login"), "/api/auth/login/")


class SetBusinessCurrencyCommandTests(APITestCase):
    def test_dry_run_exclude_and_apply(self):
        from io import StringIO

        from django.core.management import call_command

        a = BusinessModel.objects.create(name="A", currency="USD")
        b = BusinessModel.objects.create(name="B", currency="USD")
        c = BusinessModel.objects.create(name="C", currency="BDT")
        self.assertEqual(BusinessModel.objects.create(name="D").currency, "INR")  # new default

        out = StringIO()
        call_command("set_business_currency", stdout=out)
        self.assertIn("Dry run: 2 business(es)", out.getvalue())
        self.assertEqual(BusinessModel.objects.get(pk=a.pk).currency, "USD")

        call_command("set_business_currency", "--exclude", str(b.pk), "--apply", stdout=StringIO())
        self.assertEqual([BusinessModel.objects.get(pk=x.pk).currency for x in (a, b, c)], ["INR", "USD", "BDT"])
