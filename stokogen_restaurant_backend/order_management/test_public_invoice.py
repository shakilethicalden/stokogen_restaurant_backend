import json
from datetime import timedelta

from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant
from order_management.models import CustomerModel, OrderModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


@override_settings(PUBLIC_INVOICE_URL="https://app.example.com/r/{token}")
class PublicInvoiceTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Spice Route", address="12 MG Road", phone_number="9845000001",
                                                    email="hello@spiceroute.in", time_zone="Asia/Kolkata", currency="INR")
        cls.branch = BranchModel.objects.create(name="Indiranagar", business=cls.business, vat_tax_percentage="5.00")
        cls.table = TableModel.objects.create(branch=cls.branch, table_number="T4", capacity=4)
        cls.customer = CustomerModel.objects.create(branch=cls.branch, full_name="Asha Rao", phone="9800000000", email="asha@example.com")
        cls.waiter = StaffModel.objects.create(business=cls.business, branch=cls.branch, full_name="Ravi Waiter", email="ravi@example.com",
                                               join_date="2026-01-01", role="WAITER")
        category = MenuCategory.objects.create(branch=cls.branch, name="Mains")
        cls.item = MenuItem.objects.create(category=category, name="Biryani", sku="BIR", preparation_time=10)
        MenuItemVariant.objects.create(food_item=cls.item, name="Full", sku="BIR-F", base_price="300.00", is_default=True)

    def setUp(self):
        cache.clear()  # throttle counters
        self.client.force_authenticate(self.owner)

    def create_order(self):
        response = self.client.post("/api/orders/", {
            "branch_id": str(self.branch.pk), "order_type": "DINE_IN", "table_ids": [str(self.table.pk)],
            "customer_id": str(self.customer.pk), "waiter_id": str(self.waiter.pk), "notes": "Internal: VIP, comp dessert",
            "items": [{"menu_item_id": str(self.item.pk), "quantity": 2, "note": "Less spicy"}],
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response.data["data"]

    def public(self, token):
        self.client.force_authenticate(None)
        return self.client.get(f"/api/public/orders/{token}/")

    def test_order_has_token_and_public_invoice_shows_only_invoice_data(self):
        order = self.create_order()
        token = order["share_token"]
        self.assertGreaterEqual(len(token), 20)
        self.assertEqual(order["share_url"], f"https://app.example.com/r/{token}")
        self.assertEqual(self.client.get(f"/api/orders/{order['id']}/").data["data"]["share_token"], token)
        self.client.post("/api/payments/", {"order_id": order["id"], "amount": "100.00", "payment_method": "CASH",
                                            "transaction_reference": "DRAWER-2"}, format="json")

        response = self.public(token)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        data = response.data["data"]
        self.assertEqual((data["order_number"], data["order_type"], data["tables"]), (order["order_number"], "DINE_IN", ["T4"]))
        self.assertEqual(data["customer"], {"name": "Asha Rao"})
        self.assertEqual(data["business"]["name"], "Spice Route")
        self.assertEqual(data["branch"], {"name": "Indiranagar"})
        self.assertEqual(data["items"][0]["note"], "Less spicy")
        self.assertEqual((data["payable_amount"], data["paid_amount"], data["balance"]), ("630.00", "100.00", "530.00"))
        self.assertEqual(set(data["payments"][0]), {"method", "method_display", "amount", "paid_at"})
        self.assertEqual(data["currency"]["code"], "INR")
        body = json.dumps(response.data)
        for secret in ("asha@example.com", "9800000000", "Ravi Waiter", "ravi@example.com", "owner@example.com",
                       "DRAWER-2", "Internal: VIP", str(self.waiter.pk), order["id"]):
            self.assertNotIn(secret, body)

    def test_unknown_rotated_and_expired_links_are_404(self):
        order = self.create_order()
        old = order["share_token"]
        self.assertEqual(self.public("not-a-real-token-123456").status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(self.owner)
        rotated = self.client.post(f"/api/orders/{order['id']}/share-token/rotate/")
        self.assertEqual(rotated.status_code, status.HTTP_200_OK, rotated.data)
        new = rotated.data["data"]["share_token"]
        self.assertNotEqual(new, old)
        self.assertEqual(rotated.data["data"]["share_url"], f"https://app.example.com/r/{new}")
        self.assertEqual(self.public(old).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.public(new).status_code, status.HTTP_200_OK)

        OrderModel.objects.filter(pk=order["id"]).update(share_token_created_at=timezone.now() - timedelta(days=31))
        with self.settings(PUBLIC_INVOICE_LINK_DAYS=30):
            self.assertEqual(self.public(new).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.public(new).status_code, status.HTTP_200_OK)  # 0 = no expiry

    def test_public_link_ignores_a_bad_auth_header_and_is_rate_limited(self):
        token = self.create_order()["share_token"]
        self.client.force_authenticate(None)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer garbage")
        self.assertEqual(self.client.get(f"/api/public/orders/{token}/").status_code, status.HTTP_200_OK)
        self.client.credentials()
        cache.clear()
        rates = {"public_invoice": "2/minute"}
        with mock_rates(rates):
            codes = [self.client.get(f"/api/public/orders/{token}/").status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_rotate_needs_order_write_access(self):
        order = self.create_order()
        super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        self.client.force_authenticate(super_admin)
        self.assertEqual(self.client.post(f"/api/orders/{order['id']}/share-token/rotate/").status_code, status.HTTP_403_FORBIDDEN)

    def test_backfill_gives_old_orders_a_token(self):
        order = OrderModel.objects.get(pk=self.create_order()["id"])
        OrderModel.objects.filter(pk=order.pk).update(share_token=None, share_token_created_at=None)
        call_command("backfill_existing_data", stdout=StringIO())
        order.refresh_from_db()
        self.assertGreaterEqual(len(order.share_token), 20)


def mock_rates(rates):
    from unittest import mock

    from rest_framework.throttling import ScopedRateThrottle

    return mock.patch.object(ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, **rates})


class PhoneCountryCodeTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="o@example.com", email="o@example.com", role=User.Role.BUSINESS_ADMIN)
        self.business = BusinessModel.objects.create(owner=self.owner, name="Dhaka Grill", email="d@example.com", phone_number="0170",
                                                     time_zone="Asia/Dhaka")
        self.client.force_authenticate(self.owner)

    def test_default_from_time_zone_then_editable(self):
        self.assertEqual(self.client.get("/api/businesses/me/").data["data"]["phone_country_code"], "880")
        response = self.client.patch("/api/businesses/me/", {"phone_country_code": "+91"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["data"]["phone_country_code"], "91")
        self.assertIn("phone_country_code", self.client.patch("/api/businesses/me/", {"phone_country_code": "08x"}, format="json").data)

    def test_staff_can_read_it(self):
        staff = User.objects.create_user(username="c@example.com", email="c@example.com", role=User.Role.CASHIER)
        branch = BranchModel.objects.create(name="Main", business=self.business)
        StaffModel.objects.create(user=staff, business=self.business, branch=branch, full_name="C", email="c@example.com",
                                  join_date="2026-01-01", role="CASHIER")
        self.client.force_authenticate(staff)
        self.assertEqual(self.client.get("/api/businesses/me/").data["data"]["phone_country_code"], "880")

    def test_registration_and_backfill(self):
        self.client.force_authenticate(None)
        payload = {"email": "new@example.com", "business_name": "Kolkata Kitchen", "contact_person": "A", "business_address": "Road",
                   "business_phone_number": "9830000000", "business_email": "kk@example.com", "time_zone": "Asia/Kolkata"}
        response = self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(BusinessModel.objects.get(name="Kolkata Kitchen").phone_country_code, "91")

        BusinessModel.objects.filter(pk=self.business.pk).update(phone_country_code="")
        call_command("backfill_existing_data", stdout=StringIO())
        self.assertEqual(BusinessModel.objects.get(pk=self.business.pk).phone_country_code, "880")
