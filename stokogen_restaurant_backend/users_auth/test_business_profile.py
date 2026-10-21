import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User
from users_auth.serializers import get_tokens_for_user

MEDIA_ROOT = tempfile.mkdtemp()


def png(name="logo.png", size=(10, 10)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BusinessProfileAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        cls.waiter = User.objects.create_user(username="waiter@example.com", email="waiter@example.com", role=User.Role.WAITER)
        cls.business = BusinessModel.objects.create(
            owner=cls.owner, name="Restaurant", contact_person="Owner", address="Road 1", phone_number="0170000001",
            email="restaurant@example.com",
        )
        cls.other = BusinessModel.objects.create(owner=cls.other_owner, name="Cafe", phone_number="0170000002", email="cafe@example.com")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        StaffModel.objects.create(user=cls.waiter, business=cls.business, branch=cls.branch, full_name="Waiter",
                                  email="waiter@example.com", join_date="2026-01-01", role="WAITER")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user)['access']}")

    def setUp(self):
        self.auth(self.owner)

    def test_owner_edits_own_business(self):
        response = self.client.patch("/api/businesses/me/", {"name": "New Restaurant", "time_zone": "Asia/Dhaka"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual((response.data["data"]["name"], response.data["data"]["time_zone"]), ("New Restaurant", "Asia/Dhaka"))
        self.assertEqual(self.client.get("/api/businesses/me/").data["data"]["name"], "New Restaurant")
        self.assertEqual(self.client.get(f"/api/branches/{self.branch.pk}/").data["data"]["effective_time_zone"], "Asia/Dhaka")
        by_id = self.client.patch(f"/api/businesses/{self.business.pk}/", {"website": "https://food.example.com"}, format="json")
        self.assertEqual(by_id.data["data"]["website"], "https://food.example.com")

        full = {"name": "Full", "contact_person": "Me", "address": "Road 2", "phone_number": "0170000009",
                "email": "full@example.com", "time_zone": "UTC"}
        self.assertEqual(self.client.put("/api/businesses/me/", full, format="json").status_code, status.HTTP_200_OK)
        self.assertIn("time_zone", self.client.put("/api/businesses/me/", {**full, "time_zone": ""}, format="json").data)
        self.assertIn("email", self.client.put("/api/businesses/me/", {"name": "Only Name"}, format="json").data)

    def test_validation(self):
        for payload, field in (
            ({"name": "cafe"}, "name"),
            ({"email": "CAFE@example.com"}, "email"),
            ({"phone_number": "0170000002"}, "phone_number"),
            ({"time_zone": "Mars/Base"}, "time_zone"),
            ({"name": ""}, "name"),
            ({"is_active": False}, "is_active"),
            ({"website": "not a url"}, "website"),
        ):
            self.assertIn(field, self.client.patch("/api/businesses/me/", payload, format="json").data, payload)
        self.assertEqual(self.client.patch("/api/businesses/me/", {"name": "RESTAURANT"}, format="json").status_code, status.HTTP_200_OK)

    def test_access_rules(self):
        self.assertEqual(self.client.patch(f"/api/businesses/{self.other.pk}/", {"name": "Hacked"}, format="json").status_code,
                         status.HTTP_404_NOT_FOUND)
        self.auth(self.waiter)
        me = self.client.get("/api/businesses/me/")
        self.assertEqual((me.status_code, me.data["data"]["name"]), (status.HTTP_200_OK, "Restaurant"))
        self.assertEqual(self.client.patch("/api/businesses/me/", {"name": "X"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f"/api/businesses/{self.business.pk}/", {"name": "X"}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.auth(self.super_admin)
        self.assertEqual(self.client.get("/api/businesses/me/").status_code, status.HTTP_404_NOT_FOUND)

    def test_super_admin_suspends_and_reactivates(self):
        self.auth(self.super_admin)
        self.assertFalse(self.client.patch(f"/api/businesses/{self.business.pk}/", {"is_active": False}, format="json").data["data"]["is_active"])
        self.auth(self.owner)
        self.assertEqual(self.client.patch("/api/businesses/me/", {"name": "X"}, format="json").status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertEqual(self.client.get("/api/businesses/me/").data["data"]["subscription_status"], "suspended")
        self.auth(self.super_admin)
        self.client.patch(f"/api/businesses/{self.business.pk}/", {"is_active": True}, format="json")
        self.auth(self.owner)
        self.assertEqual(self.client.patch("/api/businesses/me/", {"name": "Back"}, format="json").status_code, status.HTTP_200_OK)

    def test_logo_upload_replace_and_remove(self):
        first = self.client.patch("/api/businesses/me/", {"logo": png("first.png")}, format="multipart")
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.assertIn("business/logos/first", first.data["data"]["logo"])
        self.business.refresh_from_db()
        old_path = self.business.logo.path

        self.client.patch("/api/businesses/me/", {"logo": png("second.png")}, format="multipart")
        self.business.refresh_from_db()
        self.assertIn("second", self.business.logo.name)
        self.assertFalse(self.business.logo.storage.exists(old_path))

        text = SimpleUploadedFile("logo.png", b"not an image", content_type="image/png")
        self.assertIn("logo", self.client.patch("/api/businesses/me/", {"logo": text}, format="multipart").data)
        # A valid PNG padded past 2 MB.
        big = SimpleUploadedFile("big.png", png().read() + b"\0" * (3 * 1024 * 1024), content_type="image/png")
        self.assertIn("2 MB", str(self.client.patch("/api/businesses/me/", {"logo": big}, format="multipart").data))

        cleared = self.client.patch("/api/businesses/me/", {"logo": None}, format="json")
        self.assertIsNone(cleared.data["data"]["logo"])
