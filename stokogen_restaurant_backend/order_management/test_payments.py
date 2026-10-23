from decimal import Decimal

from rest_framework.test import APITestCase

from branches.models import TableModel
from kitchen_management.models import KitchenTicketModel
from order_management.models import OrderModel, PaymentModel
from order_management.tests import CustomerAndReservationAPITests


class PaymentAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        CustomerAndReservationAPITests.setUpTestData.__func__(cls)
        cls.order = OrderModel.objects.create(branch=cls.branch, order_number="ORD-TEST-1", subtotal="100.00")
        cls.order.tables.add(cls.table_one)
        cls.table_one.status = TableModel.TableStatus.OCCUPIED
        cls.table_one.save(update_fields=("status",))
        cls.foreign_order = OrderModel.objects.create(branch=cls.other_branch, order_number="ORD-TEST-2", subtotal="100.00")

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def pay(self, **overrides):
        data = {"order_id": str(self.order.pk), "amount": "40.00", "payment_method": "CASH"}
        data.update(overrides)
        return self.client.post("/api/payments/", data, format="json")

    def test_crud_totals_and_table_status(self):
        response = self.pay()
        self.assertEqual(response.status_code, 201, response.data)
        payment_id = response.data["data"]["id"]
        self.assertEqual(response.data["data"]["received_by"], self.owner.pk)
        self.order.refresh_from_db()
        self.assertEqual(self.order.paid_amount, Decimal("40.00"))
        self.assertEqual(self.order.payment_status, "PARTIAL")
        detail = self.client.get(f"/api/orders/{self.order.pk}/").data["data"]
        self.assertEqual(len(detail["payments"]), 1)
        response = self.client.patch(f"/api/payments/{payment_id}/", {"amount": "100.00"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.order.refresh_from_db()
        self.table_one.refresh_from_db()
        self.assertEqual(self.order.payment_status, "PAID")
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)
        self.assertEqual(self.client.get(f"/api/payments/{payment_id}/").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/payments/{payment_id}/").status_code, 200)
        self.order.refresh_from_db()
        self.table_one.refresh_from_db()
        self.assertEqual(self.order.paid_amount, 0)
        self.assertEqual(self.order.payment_status, "UNPAID")
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)

    def test_refunds_and_pending_payments(self):
        response = self.pay(amount="100.00", status="PENDING")
        payment_id = response.data["data"]["id"]
        self.order.refresh_from_db()
        self.assertEqual(self.order.paid_amount, 0)
        for payment_status, expected in (("COMPLETED", "PAID"), ("REFUNDED", "REFUNDED")):
            response = self.client.patch(f"/api/payments/{payment_id}/", {"status": payment_status}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.order.refresh_from_db()
            self.assertEqual(self.order.payment_status, expected)
            self.table_one.refresh_from_db()
            self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)
        self.assertEqual(self.order.paid_amount, 0)

    def test_paid_order_stays_occupied_until_manual_release(self):
        payload = CustomerAndReservationAPITests.order_payload(
            self, table_ids=[str(self.table_two.pk)], paid_amount="0.00",
        )
        created = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        order_id = created.data["data"]["id"]
        order_url = f"/api/orders/{order_id}/"
        table_url = f"/api/tables/{self.table_two.pk}/"
        payment = self.pay(order_id=order_id, amount=created.data["data"]["payable_amount"])
        self.assertEqual(payment.status_code, 201, payment.data)
        payment_url = f'/api/payments/{payment.data["data"]["id"]}/'

        detail = self.client.get(order_url)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["data"]["payment_status"], "PAID")
        self.assertEqual(detail.data["data"]["tables"][0]["status"], "OCCUPIED")
        self.assertEqual(self.client.get(table_url).data["data"]["status"], "OCCUPIED")
        updated = self.client.patch(order_url, {"notes": "Payment received"}, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["data"]["tables"][0]["status"], "OCCUPIED")
        blocked = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(blocked.status_code, 400, blocked.data)

        KitchenTicketModel.objects.filter(order_id=order_id).update(status=KitchenTicketModel.Status.SERVED)
        released = self.client.post(f"{order_url}release-table/", format="json")
        self.assertEqual(released.status_code, 200, released.data)
        self.assertEqual(self.client.get(table_url).data["data"]["status"], "AVAILABLE")
        # Editing historical orders/payments must not occupy a released table again.
        self.assertEqual(self.client.patch(order_url, {"notes": "Service ended"}).status_code, 200)
        self.assertEqual(self.client.patch(payment_url, {"status": "REFUNDED"}).status_code, 200)
        self.assertEqual(self.client.delete(payment_url).status_code, 200)
        pending = self.pay(order_id=order_id, amount="1.00", status="PENDING")
        self.assertEqual(pending.status_code, 201, pending.data)
        self.assertEqual(self.client.get(table_url).data["data"]["status"], "AVAILABLE")

    def test_validation_and_rollback(self):
        for amount in ("0", "-1", "100.01"):
            self.assertEqual(self.pay(amount=amount).status_code, 400)
        self.assertFalse(self.order.payments.exists())
        payment_id = self.pay(amount="60.00").data["data"]["id"]
        self.assertEqual(self.pay(amount="50.00").status_code, 400)
        self.assertEqual(self.order.payments.count(), 1)
        response = self.client.patch(f"/api/payments/{payment_id}/", {"amount": "101.00"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PaymentModel.objects.get(pk=payment_id).amount, Decimal("60.00"))
        self.assertEqual(self.client.patch(f"/api/orders/{self.order.pk}/", {"paid_amount": "5.00"}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/orders/{self.order.pk}/", {"discount_amount": "90.00"}).status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.discount_amount, 0)

    def test_branch_permissions_filters_and_immutable_order(self):
        payment_id = self.pay().data["data"]["id"]
        foreign = PaymentModel.objects.create(order=self.foreign_order, amount="5.00", payment_method="CARD")
        self.assertEqual(self.pay(order_id=str(self.foreign_order.pk)).status_code, 400)
        for method in (self.client.get, self.client.patch, self.client.delete):
            self.assertEqual(method(f"/api/payments/{foreign.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/api/payments/?payment_method=CASH&status=COMPLETED").data["count"], 1)
        self.assertEqual(self.client.get("/api/payments/?order_id=invalid").status_code, 400)
        other = OrderModel.objects.create(branch=self.branch, order_number="ORD-TEST-3", subtotal="100.00")
        self.assertEqual(self.client.patch(f"/api/payments/{payment_id}/", {"order_id": str(other.pk)}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/orders/{self.order.pk}/", {"branch_id": str(self.second_branch.pk), "table_ids": [], "order_type": "TAKEAWAY"}, format="json").status_code, 400)
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.get("/api/payments/").data["count"], 1)
        self.assertEqual(self.pay().status_code, 201)
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self.client.get("/api/payments/").data["count"], 3)
        self.assertEqual(self.pay().status_code, 403)
        self.assertEqual(self.client.patch(f"/api/payments/{payment_id}/", {"amount": "1.00"}).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/payments/{payment_id}/").status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/payments/").status_code, 401)

    def test_existing_paid_balance_is_preserved(self):
        self.order.paid_amount = Decimal("25.00")
        self.order.save()
        self.assertEqual(self.pay().status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.paid_amount, Decimal("65.00"))
        self.assertEqual(self.order.payments.count(), 2)

    def test_other_unpaid_order_keeps_table_occupied(self):
        OrderModel.objects.create(branch=self.branch, order_number="ORD-TEST-3", subtotal="10.00").tables.add(self.table_one)
        self.assertEqual(self.pay(amount="100.00").status_code, 201)
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)
