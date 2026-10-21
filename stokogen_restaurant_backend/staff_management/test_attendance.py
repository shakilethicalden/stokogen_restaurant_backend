from datetime import time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from staff_management.models import AttendanceModel, ShiftModel, StaffModel
from users_auth.models import BusinessModel, User

DHAKA = ZoneInfo("Asia/Dhaka")


class ShiftAttendanceAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.manager = User.objects.create_user(username="manager", email="manager@example.com", role=User.Role.MANAGER)
        cls.waiter = User.objects.create_user(username="waiter", email="waiter@example.com", role=User.Role.WAITER)
        cls.other_owner = User.objects.create_user(username="other", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant", time_zone="Asia/Dhaka")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other")
        cls.manager_staff = StaffModel.objects.create(user=cls.manager, business=cls.business, full_name="Manager",
                                                      email=cls.manager.email, role="MANAGER", join_date="2026-10-01")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business, branch_manager=cls.manager_staff)
        cls.second_branch = BranchModel.objects.create(name="Second", business=cls.business)
        BranchModel.objects.create(name="Other Main", business=cls.other_business)
        cls.manager_staff.branch = cls.branch
        cls.manager_staff.save()
        cls.waiter_staff = StaffModel.objects.create(user=cls.waiter, business=cls.business, branch=cls.branch,
                                                     full_name="Waiter", email=cls.waiter.email, join_date="2026-10-01")
        cls.cook = StaffModel.objects.create(business=cls.business, branch=cls.branch, full_name="Cook",
                                             email="cook@example.com", role="KITCHEN", join_date="2026-10-01")
        cls.remote = StaffModel.objects.create(business=cls.business, branch=cls.second_branch, full_name="Remote",
                                               email="remote@example.com", join_date="2026-10-01")

    def shift_payload(self, staff=None, start=None, hours=4, **overrides):
        start = start or timezone.localtime(timezone.now(), DHAKA) - timedelta(minutes=10)
        data = {
            "staff_id": str((staff or self.waiter_staff).pk),
            "date": str(start.date()),
            "start_time": start.strftime("%H:%M"),
            "end_time": (start + timedelta(hours=hours)).strftime("%H:%M"),
        }
        data.update(overrides)
        return data

    def test_shift_crud_and_rules(self):
        self.client.force_authenticate(self.manager)
        night = self.client.post("/api/shifts/", self.shift_payload(date="2026-11-01", start_time="22:00", end_time="06:00",
                                                                     break_minutes=30), format="json")
        self.assertEqual(night.status_code, status.HTTP_201_CREATED, night.data)
        data = night.data["data"]
        self.assertEqual((data["starts_at"], data["ends_at"]), ("2026-11-01T22:00:00+06:00", "2026-11-02T06:00:00+06:00"))
        self.assertEqual((data["scheduled_minutes"], data["branch_id"]), (450, self.branch.pk))

        overlap = self.client.post("/api/shifts/", self.shift_payload(date="2026-11-02", start_time="05:00", end_time="09:00"), format="json")
        self.assertIn("already has a shift on 2026-11-01 from 22:00 to 06:00", str(overlap.data))
        self.assertIn("break_minutes", self.client.post("/api/shifts/", self.shift_payload(date="2026-11-05", start_time="10:00",
                                                                                          end_time="11:00", break_minutes=60), format="json").data)
        self.assertIn("staff_id", self.client.post("/api/shifts/", self.shift_payload(staff=self.remote, date="2026-11-05"), format="json").data,
                      "A manager only manages their own branch's staff.")
        moved = self.client.patch(f"/api/shifts/{data['id']}/", {"end_time": "04:00"}, format="json")
        self.assertEqual(moved.data["data"]["scheduled_minutes"], 330)

        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post("/api/shifts/", self.shift_payload(staff=self.remote, date="2026-11-05"), format="json").status_code,
                         status.HTTP_201_CREATED)
        self.assertEqual(self.client.get("/api/shifts/?date_from=2026-11-01&date_to=2026-11-30").data["count"], 2)

        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.client.get("/api/shifts/").data["count"], 1, "Staff see only their own shifts.")
        self.assertEqual(self.client.post("/api/shifts/", self.shift_payload(date="2026-11-09"), format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f"/api/shifts/{data['id']}/").status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(f"/api/shifts/{data['id']}/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("staff_id", self.client.post("/api/shifts/", self.shift_payload(date="2026-11-09"), format="json").data)

    def test_bulk_shifts_all_or_nothing(self):
        self.client.force_authenticate(self.manager)
        payload = {"staff_ids": [str(self.waiter_staff.pk), str(self.cook.pk)], "dates": ["2026-11-10", "2026-11-11", "2026-11-12"],
                   "start_time": "09:00", "end_time": "17:00", "break_minutes": 60}
        created = self.client.post("/api/shifts/bulk/", payload, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.assertEqual(len(created.data["data"]), 6)

        payload["dates"] = ["2026-11-12", "2026-11-13"]
        rejected = self.client.post("/api/shifts/bulk/", payload, format="json")
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual({row["date"] for row in rejected.data["shifts"]}, {"2026-11-12"})
        self.assertEqual(ShiftModel.objects.count(), 6)

    def test_clock_in_and_out(self):
        self.client.force_authenticate(self.manager)
        shift = self.client.post("/api/shifts/", self.shift_payload(), format="json").data["data"]

        self.client.force_authenticate(self.waiter)
        self.assertFalse(self.client.get("/api/attendance/current/").data["data"]["on_duty"])
        clocked = self.client.post("/api/attendance/clock-in/", {"note": "Bus was late"}, format="json")
        self.assertEqual(clocked.status_code, status.HTTP_201_CREATED, clocked.data)
        record = clocked.data["data"]
        self.assertEqual((str(record["shift_id"]), record["source"], record["is_open"]), (shift["id"], "SELF", True))
        self.assertIn(record["late_minutes"], (9, 10, 11))
        self.assertIn("already clocked in", str(self.client.post("/api/attendance/clock-in/").data))

        current = self.client.get("/api/attendance/current/").data["data"]
        self.assertEqual((current["on_duty"], str(current["shift"]["id"])), (True, shift["id"]))

        out = self.client.post("/api/attendance/clock-out/", {}, format="json")
        self.assertEqual(out.status_code, status.HTTP_200_OK, out.data)
        self.assertFalse(out.data["data"]["is_open"])
        self.assertIn("not clocked in", str(self.client.post("/api/attendance/clock-out/").data))
        self.assertEqual(self.client.get("/api/attendance/").data["count"], 1)

        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post("/api/attendance/clock-in/").status_code, status.HTTP_403_FORBIDDEN,
                         "A business admin has no staff profile to clock in with.")

    def test_clock_in_without_shift(self):
        self.client.force_authenticate(self.waiter)
        record = self.client.post("/api/attendance/clock-in/").data["data"]
        self.assertEqual((record["shift_id"], record["branch_id"], record["late_minutes"]), (None, self.branch.pk, 0))

    def test_manual_entry_and_corrections(self):
        start = timezone.now() - timedelta(hours=10)
        payload = {"staff_id": str(self.cook.pk), "clock_in": start.isoformat(), "clock_out": (start + timedelta(hours=8)).isoformat()}
        self.client.force_authenticate(self.manager)
        self.assertIn("note", self.client.post("/api/attendance/", payload, format="json").data)
        created = self.client.post("/api/attendance/", {**payload, "note": "Forgot to clock in"}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        record = created.data["data"]
        self.assertEqual((record["source"], record["worked_minutes"], record["created_by"]), ("MANUAL", 480, "manager@example.com"))

        overlap = {**payload, "clock_in": (start + timedelta(hours=7)).isoformat(), "clock_out": (start + timedelta(hours=9)).isoformat(), "note": "x"}
        self.assertIn("overlaps", str(self.client.post("/api/attendance/", overlap, format="json").data))
        future = {**payload, "clock_in": (timezone.now() + timedelta(hours=1)).isoformat(), "clock_out": None, "note": "x"}
        self.assertIn("future", str(self.client.post("/api/attendance/", future, format="json").data))

        fixed = self.client.patch(f"/api/attendance/{record['id']}/", {"clock_out": (start + timedelta(hours=9)).isoformat(), "note": "Stayed late"},
                                  format="json")
        self.assertEqual(fixed.data["data"]["worked_minutes"], 540)

        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.client.post("/api/attendance/", {**payload, "staff_id": str(self.waiter_staff.pk), "note": "x"}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f"/api/attendance/{record['id']}/").status_code, status.HTTP_404_NOT_FOUND)

    def test_summary(self):
        today = timezone.localdate(timezone=DHAKA)
        past = today - timedelta(days=2)
        nine, five = time(9), time(17)
        ShiftModel.objects.create(staff=self.cook, branch=self.branch, date=past, start_time=nine, end_time=five, break_minutes=60)
        worked = ShiftModel.objects.create(staff=self.waiter_staff, branch=self.branch, date=past, start_time=nine, end_time=five)
        AttendanceModel.objects.create(staff=self.waiter_staff, branch=self.branch, shift=worked,
                                       clock_in=worked.starts_at + timedelta(minutes=15), clock_out=worked.ends_at - timedelta(minutes=30))
        self.client.force_authenticate(self.manager)
        response = self.client.get(f"/api/attendance/summary/?date_from={past}&date_to={today}")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        rows = {row["staff"]["full_name"]: row for row in response.data["data"]["staff"]}
        self.assertEqual((rows["Cook"]["scheduled_minutes"], rows["Cook"]["absent_shifts"], rows["Cook"]["worked_minutes"]), (420, 1, 0))
        waiter = rows["Waiter"]
        self.assertEqual((waiter["attended_shifts"], waiter["late_count"], waiter["late_minutes"], waiter["left_early_count"], waiter["worked_minutes"]),
                         (1, 1, 15, 1, 435))

        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.client.get(f"/api/attendance/summary/?date_from={past}&date_to={today}").status_code, status.HTTP_403_FORBIDDEN)
