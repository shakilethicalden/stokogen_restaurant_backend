from datetime import time, timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import TableModel
from order_management.models import ReservationModel
from order_management import tests as order_tests

FUTURE = timezone.localdate() + timedelta(days=3)


class ReservationWindowAPITests(APITestCase):
    setUpTestData = classmethod(order_tests.CustomerAndReservationAPITests.setUpTestData.__func__)
    order_payload = order_tests.CustomerAndReservationAPITests.order_payload

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def reserve(self, tables, when=None, at="19:00:00", **overrides):
        data = {
            "branch_id": str(self.branch.pk),
            "table_ids": [str(table.pk) for table in tables],
            "guest_name": "Guest",
            "guest_phone": "01700000011",
            "reservation_date": str(when or FUTURE),
            "reservation_time": at,
            "number_of_guests": 2,
            "status": ReservationModel.Status.CONFIRMED,
        }
        data.update(overrides)
        return self.client.post("/api/reservations/", data, format="json")

    def reserve_soon(self, tables, minutes=10, **overrides):
        start = timezone.localtime() + timedelta(minutes=minutes)
        return self.reserve(tables, when=start.date(), at=start.strftime("%H:%M:00"), **overrides)

    def test_overlapping_bookings_are_blocked(self):
        first = self.reserve([self.table_one])
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(first.data["data"]["duration_minutes"], 90)
        clash = self.reserve([self.table_one, self.table_two], at="20:00:00", number_of_guests=3)
        self.assertEqual(clash.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Table T1 is reserved", str(clash.data["table_ids"]))
        self.assertFalse(ReservationModel.objects.filter(reservation_time="20:00").exists())
        self.assertEqual(self.reserve([self.table_one], at="20:30:00").status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.reserve([self.table_two], at="19:00:00").status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.reserve([self.table_one], at="18:00:00", duration_minutes=60).status_code, status.HTTP_201_CREATED)

        reservation_id = first.data["data"]["id"]
        self.client.patch(f"/api/reservations/{reservation_id}/", {"status": "CANCELLED"}, format="json")
        replacement = self.reserve([self.table_one], at="19:15:00", duration_minutes=60)
        self.assertEqual(replacement.status_code, status.HTTP_201_CREATED, replacement.data)
        reactivate = self.client.patch(f"/api/reservations/{reservation_id}/", {"status": "CONFIRMED"}, format="json")
        self.assertIn("table_ids", reactivate.data)

    def test_past_and_out_of_hours_bookings_are_rejected(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        self.assertIn("reservation_time", self.reserve([self.table_one], when=yesterday).data)
        self.branch.opening_time, self.branch.closing_time = time(10), time(22)
        self.branch.save()
        self.assertIn("reservation_time", self.reserve([self.table_one], at="21:00:00").data)
        self.assertIn("reservation_time", self.reserve([self.table_one], at="09:00:00").data)
        self.assertEqual(self.reserve([self.table_one], at="20:30:00").status_code, status.HTTP_201_CREATED)
        self.branch.opening_time, self.branch.closing_time = time(18), time(2)
        self.branch.save()
        self.assertEqual(self.reserve([self.table_two], at="00:30:00").status_code, status.HTTP_201_CREATED)
        self.assertIn("reservation_time", self.reserve([self.table_two], at="12:00:00").data)

    def test_held_table_blocks_other_orders_until_guest_is_seated(self):
        future = self.reserve([self.table_two])
        self.assertEqual(future.status_code, status.HTTP_201_CREATED)
        walk_in = self.client.post("/api/orders/", self.order_payload(table_ids=[str(self.table_two.pk)]), format="json")
        self.assertEqual(walk_in.status_code, status.HTTP_201_CREATED, walk_in.data)

        reservation = self.reserve_soon([self.table_one])
        self.assertEqual(reservation.status_code, status.HTTP_201_CREATED, reservation.data)
        self.assertEqual(reservation.data["data"]["tables"][0]["status"], TableModel.TableStatus.RESERVED)
        blocked = self.client.post("/api/orders/", self.order_payload(), format="json")
        self.assertIn("reservation_id", str(blocked.data["table_ids"]))

        payload = self.order_payload(reservation_id=reservation.data["data"]["id"])
        payload.pop("table_ids")
        seated = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(seated.status_code, status.HTTP_201_CREATED, seated.data)
        order = seated.data["data"]
        self.assertEqual([t["id"] for t in order["tables"]], [str(self.table_one.pk)])
        self.assertEqual(order["tables"][0]["status"], TableModel.TableStatus.OCCUPIED)
        self.assertEqual(order["reservation"]["status"], ReservationModel.Status.COMPLETED)
        self.assertEqual(order["guest_count"], 2)
        detail = self.client.get(f"/api/reservations/{reservation.data['data']['id']}/").data["data"]
        self.assertEqual(detail["order_id"], order["id"])

        again = self.order_payload(reservation_id=reservation.data["data"]["id"], table_ids=[])
        self.assertIn("reservation_id", self.client.post("/api/orders/", again, format="json").data)

    def test_cancelling_reservation_keeps_occupied_table_occupied(self):
        order = self.client.post("/api/orders/", self.order_payload(table_ids=[str(self.table_two.pk)]), format="json")
        self.assertEqual(order.status_code, status.HTTP_201_CREATED, order.data)
        reservation = self.reserve([self.table_two])
        self.client.patch(f"/api/reservations/{reservation.data['data']['id']}/", {"status": "CANCELLED"}, format="json")
        self.client.delete(f"/api/reservations/{reservation.data['data']['id']}/")
        self.table_two.refresh_from_db()
        self.assertEqual(self.table_two.status, TableModel.TableStatus.OCCUPIED)
        self.assertIn("occupied", str(self.reserve_soon([self.table_two]).data["table_ids"]))

    def test_no_show_frees_the_table(self):
        future = self.reserve([self.table_one])
        early = self.client.post(f"/api/reservations/{future.data['data']['id']}/no-show/")
        self.assertEqual(early.status_code, status.HTTP_400_BAD_REQUEST)
        late = self.reserve_soon([self.table_one], minutes=-5)
        self.assertEqual(late.status_code, status.HTTP_201_CREATED, late.data)
        response = self.client.post(f"/api/reservations/{late.data['data']['id']}/no-show/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["data"]["status"], ReservationModel.Status.NO_SHOW)
        self.assertEqual(response.data["data"]["tables"][0]["status"], TableModel.TableStatus.AVAILABLE)
        self.assertEqual(self.client.post(f"/api/reservations/{late.data['data']['id']}/no-show/").status_code, 400)

    def test_availability_lists_free_tables(self):
        self.reserve([self.table_one])
        url = f"/api/reservations/availability/?branch_id={self.branch.pk}&date={FUTURE}&time=19:30&guests=5"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        data = response.data["data"]
        rows = {row["table_number"]: row for row in data["tables"]}
        self.assertFalse(rows["T1"]["available"])
        self.assertEqual(len(rows["T1"]["conflicts"]), 1)
        self.assertTrue(rows["T2"]["available"])
        self.assertEqual((data["available_capacity"], data["enough_capacity"]), (4, False))

        self.client.post("/api/orders/", self.order_payload(table_ids=[str(self.table_two.pk)]), format="json")
        now = timezone.localtime()
        soon = self.client.get(f"/api/reservations/availability/?branch_id={self.branch.pk}&date={now.date()}&time={now:%H:%M}")
        self.assertTrue({row["table_number"]: row for row in soon.data["data"]["tables"]}["T2"]["occupied"])
        later = self.client.get(f"/api/reservations/availability/?branch_id={self.branch.pk}&date={FUTURE}&time=12:00")
        self.assertTrue({row["table_number"]: row for row in later.data["data"]["tables"]}["T2"]["available"])

        other = self.client.get(f"/api/reservations/availability/?branch_id={self.other_branch.pk}&date={FUTURE}&time=19:30")
        self.assertEqual(other.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

    def test_table_status_cannot_be_set_to_reserved_manually(self):
        response = self.client.patch(f"/api/tables/{self.table_one.pk}/", {"status": "RESERVED"}, format="json")
        self.assertIn("status", response.data)
