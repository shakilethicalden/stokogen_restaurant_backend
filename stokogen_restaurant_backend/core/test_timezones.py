from datetime import time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant
from users_auth.models import BusinessModel, User
from users_auth.serializers import get_tokens_for_user


class TimeZoneAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Global Foods", time_zone="Asia/Dhaka")
        cls.dhaka = BranchModel.objects.create(name="Dhaka", business=cls.business)
        cls.new_york = BranchModel.objects.create(name="New York", business=cls.business, time_zone="America/New_York")
        cls.dhaka_table = TableModel.objects.create(branch=cls.dhaka, table_number="D1", capacity=4)
        cls.ny_table = TableModel.objects.create(branch=cls.new_york, table_number="N1", capacity=4)

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def reserve(self, branch, table, local_start):
        return self.client.post("/api/reservations/", {
            "branch_id": str(branch.pk), "table_ids": [str(table.pk)], "guest_name": "Guest", "guest_phone": "01700000001",
            "reservation_date": str(local_start.date()), "reservation_time": local_start.strftime("%H:%M:00"),
            "number_of_guests": 2, "status": "CONFIRMED",
        }, format="json")

    def test_time_zone_list_and_registration(self):
        self.client.force_authenticate(None)
        zones = self.client.get("/api/time-zones/")
        self.assertEqual(zones.status_code, status.HTTP_200_OK)
        self.assertIn("Asia/Dhaka", zones.data["data"])
        payload = {
            "email": "new@example.com", "business_name": "Tokyo Ramen", "contact_person": "Owner", "business_address": "Road 1",
            "business_phone_number": "01700000002", "business_email": "ramen@example.com", "time_zone": "Mars/Base",
        }
        self.assertIn("time_zone", self.client.post("/api/auth/register/business-admin/", payload, format="json").data)
        payload["time_zone"] = "Asia/Tokyo"
        response = self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["business"]["time_zone"], "Asia/Tokyo")
        payload.update(email="utc@example.com", business_name="Default", business_phone_number="01700000003",
                       business_email="default@example.com")
        payload.pop("time_zone")
        self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(BusinessModel.objects.get(name="Default").time_zone, "UTC")
        payload.update(email="device@example.com", business_name="Device", business_phone_number="01700000004",
                       business_email="device@example.com")
        self.client.post("/api/auth/register/business-admin/", payload, format="json", HTTP_X_TIMEZONE="Asia/Dhaka")
        self.assertEqual(BusinessModel.objects.get(name="Device").time_zone, "Asia/Dhaka")

    def test_business_on_default_utc_adopts_the_device_zone(self):
        owner = User.objects.create_user(username="utc@example.com", email="utc@example.com", role=User.Role.BUSINESS_ADMIN)
        business = BusinessModel.objects.create(owner=owner, name="Unset")
        self.client.force_authenticate(None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(owner)['access']}")
        self.client.get("/api/branches/", HTTP_X_TIMEZONE="Not/AZone")
        business.refresh_from_db()
        self.assertEqual(business.time_zone, "UTC")
        self.client.get("/api/branches/", HTTP_X_TIMEZONE="Asia/Dhaka")
        business.refresh_from_db()
        self.assertEqual(business.time_zone, "Asia/Dhaka")
        # A zone the business already has is never replaced by a device.
        self.client.get("/api/branches/", HTTP_X_TIMEZONE="Europe/Paris")
        business.refresh_from_db()
        self.assertEqual(business.time_zone, "Asia/Dhaka")

    def test_new_branch_takes_the_device_zone(self):
        same = self.client.post("/api/branches/", {"name": "Uttara"}, format="json", HTTP_X_TIMEZONE="Asia/Dhaka")
        self.assertEqual(same.status_code, status.HTTP_201_CREATED, same.data)
        self.assertEqual((same.data["data"]["time_zone"], same.data["data"]["effective_time_zone"]), ("", "Asia/Dhaka"))
        dubai = self.client.post("/api/branches/", {"name": "Dubai"}, format="json", HTTP_X_TIMEZONE="Asia/Dubai")
        self.assertEqual(dubai.data["data"]["time_zone"], "Asia/Dubai")
        chosen = self.client.post("/api/branches/", {"name": "Paris", "time_zone": "Europe/Paris"}, format="json",
                                  HTTP_X_TIMEZONE="Asia/Dubai")
        self.assertEqual(chosen.data["data"]["time_zone"], "Europe/Paris")

    def test_menu_hours_use_branch_local_time(self):
        """An item served from 21:00 in Dhaka can be ordered at 21:30 Dhaka time, which is 15:30 UTC."""
        local_now = timezone.localtime(timezone=ZoneInfo("Asia/Dhaka"))
        start = (local_now - timedelta(minutes=30)).time()
        item = MenuItem.objects.create(category=MenuCategory.objects.create(branch=self.dhaka, name="Dinner"), name="Burger",
                                       sku="BRG", preparation_time=1, available_from=start)
        MenuItemVariant.objects.create(food_item=item, name="Regular", sku="BRG-R", base_price="10.00", is_default=True)
        order = {"branch_id": str(self.dhaka.pk), "order_type": "TAKEAWAY", "items": [{"menu_item_id": str(item.pk), "quantity": 1}]}
        if start < local_now.time():  # Not right after midnight, where "from start" would end at midnight.
            self.assertEqual(self.client.post("/api/orders/", order, format="json").status_code, status.HTTP_201_CREATED)
        MenuItem.objects.filter(pk=item.pk).update(available_from=(local_now + timedelta(minutes=30)).time(), available_to=None)
        if (local_now + timedelta(minutes=30)).date() == local_now.date():
            response = self.client.post("/api/orders/", order, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn(f"branch time now {local_now:%H:%M} (Asia/Dhaka)", str(response.data["items"]))

    def test_branch_inherits_or_overrides_business_zone(self):
        dhaka = self.client.get(f"/api/branches/{self.dhaka.pk}/").data["data"]
        self.assertEqual((dhaka["time_zone"], dhaka["effective_time_zone"]), ("", "Asia/Dhaka"))
        updated = self.client.patch(f"/api/branches/{self.dhaka.pk}/", {"time_zone": "Europe/London"}, format="json")
        self.assertEqual(updated.data["data"]["effective_time_zone"], "Europe/London")
        self.assertIn("time_zone", self.client.patch(f"/api/branches/{self.dhaka.pk}/", {"time_zone": "Nowhere"}, format="json").data)

    def test_reservations_use_each_branch_local_time(self):
        for branch, table in ((self.dhaka, self.dhaka_table), (self.new_york, self.ny_table)):
            local_soon = timezone.localtime(timezone=ZoneInfo(self._zone(branch))) + timedelta(minutes=10)
            response = self.reserve(branch, table, local_soon)
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
            data = response.data["data"]
            self.assertEqual(data["tables"][0]["status"], TableModel.TableStatus.RESERVED, branch.name)
            self.assertEqual(data["starts_at"], local_soon.replace(second=0, microsecond=0).isoformat())

    def test_past_check_uses_branch_local_time(self):
        an_hour_ago = timezone.localtime(timezone=ZoneInfo("Asia/Dhaka")) - timedelta(hours=1)
        response = self.reserve(self.dhaka, self.dhaka_table, an_hour_ago)
        self.assertIn("reservation_time", response.data)

    def test_order_number_uses_branch_local_date(self):
        utc_date = timezone.now().date()
        zone = next(name for name in ("Pacific/Kiritimati", "Etc/GMT+12") if timezone.localdate(timezone=ZoneInfo(name)) != utc_date)
        branch = BranchModel.objects.create(name="Far Away", business=self.business, time_zone=zone)
        item = MenuItem.objects.create(category=MenuCategory.objects.create(branch=branch, name="Main"), name="Tea",
                                       sku="TEA", preparation_time=1)
        MenuItemVariant.objects.create(food_item=item, name="Cup", sku="TEA-C", base_price="10.00", is_default=True)
        response = self.client.post("/api/orders/", {
            "branch_id": str(branch.pk), "order_type": "TAKEAWAY", "items": [{"menu_item_id": str(item.pk), "quantity": 1}],
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        local_date = timezone.localdate(timezone=ZoneInfo(zone))
        self.assertEqual(response.data["data"]["order_number"], f"ORD-{local_date:%Y%m%d}-0001")

    def _zone(self, branch):
        return branch.time_zone or self.business.time_zone
