from rest_framework import status
from rest_framework.test import APITestCase

from order_management import tests as order_tests
from order_management.models import CustomerModel, LoyaltySettingsModel, LoyaltyTransactionModel, OrderModel


class LoyaltyAPITests(APITestCase):
    setUpTestData = classmethod(order_tests.CustomerAndReservationAPITests.setUpTestData.__func__)
    base_order_payload = order_tests.CustomerAndReservationAPITests.order_payload

    def setUp(self):
        self.client.force_authenticate(self.owner)
        self.customer = CustomerModel.objects.create(branch=self.branch, full_name="Loyal Customer")
        self.enable()

    def enable(self, **overrides):
        settings = {"is_enabled": True, "earn_points": 1, "earn_per_amount": "10.00", "point_value": "0.50",
                    "min_redeem_points": 10, "max_redeem_percent": 50, **overrides}
        response = self.client.patch("/api/loyalty-settings/", settings, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def points(self):
        self.customer.refresh_from_db()
        return self.customer.loyalty_points

    def order(self, customer=True):
        # Payable 220.00: 2 x (100 + 10 addon) - 5 discount + 2 tax + 3 service.
        payload = self.base_order_payload(self.customer if customer else None, order_type="TAKEAWAY", table_ids=[], paid_amount="0.00")
        response = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response.data["data"]

    def pay(self, order, **data):
        return self.client.post("/api/payments/", {"order_id": order["id"], **data}, format="json")

    def adjust(self, points, note="Welcome bonus"):
        return self.client.post(f"/api/customers/{self.customer.pk}/loyalty-adjustment/", {"points": points, "note": note}, format="json")

    def test_settings_access_and_validation(self):
        data = self.client.get("/api/loyalty-settings/").data["data"]
        self.assertEqual((data["is_enabled"], data["point_value"], data["max_redeem_percent"]), (True, "0.50", 50))
        self.assertIn("max_redeem_percent", self.client.patch("/api/loyalty-settings/", {"max_redeem_percent": 0}, format="json").data)
        self.assertIn("earn_per_amount", self.client.patch("/api/loyalty-settings/", {"earn_per_amount": "0"}, format="json").data)
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.get("/api/loyalty-settings/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.patch("/api/loyalty-settings/", {"is_enabled": False}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.super_admin)
        self.assertIn("business_id", self.client.get("/api/loyalty-settings/").data)
        self.assertEqual(self.client.get(f"/api/loyalty-settings/?business_id={self.business.pk}").status_code, status.HTTP_200_OK)

    def test_points_are_earned_when_paid_and_reversed_on_refund(self):
        order = self.order()
        cash = self.pay(order, amount="100.00", payment_method="CASH").data["data"]
        self.assertEqual(self.points(), 0, "Not earned until the order is fully paid.")
        self.pay(order, amount="120.00", payment_method="CARD")
        self.assertEqual(self.points(), 22)
        self.client.patch(f"/api/payments/{cash['id']}/", {"status": "REFUNDED"}, format="json")
        self.assertEqual(self.points(), 0)
        self.assertEqual(list(LoyaltyTransactionModel.objects.order_by("created_at").values_list("transaction_type", "points")),
                         [("EARN", 22), ("EARN_REVERSAL", -22)])

        self.enable(is_enabled=False)
        other = self.order()
        self.pay(other, amount="220.00", payment_method="CASH")
        self.assertEqual(self.points(), 0)

    def test_split_payment_with_points_and_cash(self):
        self.adjust(100)
        order = self.order()
        split = lambda **data: self.client.post("/api/payments/split/", {"order_id": order["id"], **data}, format="json")
        too_much = split(loyalty_points=40, payment_method="CASH", amount="500.00")
        self.assertEqual(too_much.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("amount", too_much.data)
        self.assertIn("50% (110.00)", str(split(loyalty_points=300, payment_method="CASH").data))
        self.assertEqual(self.points(), 100, "A failed split keeps the points and saves no payment.")
        self.assertIn("payment_method", split(loyalty_points=40, payment_method="LOYALTY_POINTS").data)

        response = split(loyalty_points=40, payment_method="CASH", notes="Counter")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data["data"]
        self.assertEqual([(p["payment_method"], p["amount"]) for p in data["payments"]], [("LOYALTY_POINTS", "20.00"), ("CASH", "200.00")])
        self.assertEqual((data["order"]["paid_amount"], data["order"]["payment_status"]), ("220.00", "PAID"))
        self.assertEqual(self.points(), 80, "40 redeemed, 20 earned on the cash.")
        self.assertIn("amount", split(loyalty_points=10, payment_method="CASH").data, "Nothing is left to pay.")

    def test_redeem_points_as_payment(self):
        self.adjust(100)
        order = self.order()
        redeemed = self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=40, amount="999.00")
        self.assertEqual(redeemed.status_code, status.HTTP_201_CREATED, redeemed.data)
        self.assertEqual((redeemed.data["data"]["amount"], redeemed.data["data"]["status"]), ("20.00", "COMPLETED"))
        self.assertEqual(self.points(), 60)
        self.assertIn("50% (110.00)", str(self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=200).data))
        self.assertIn("at least 10", str(self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=5).data))
        self.pay(order, amount="200.00", payment_method="CASH")
        self.assertEqual(self.points(), 80, "Earned 20 on the 200.00 paid in cash, nothing on the points.")

        url = f"/api/payments/{redeemed.data['data']['id']}/"
        self.assertIn("loyalty_points", self.client.patch(url, {"amount": "10.00"}, format="json").data)
        self.assertIn("payment_method", self.client.patch(url, {"payment_method": "CASH"}, format="json").data)
        self.client.patch(url, {"status": "REFUNDED"}, format="json")
        self.assertEqual(self.points(), 100, "40 points returned and the 20 earned reversed.")
        self.client.patch(url, {"status": "COMPLETED"}, format="json")
        self.assertEqual(self.points(), 80, "Redeemed again and earned again.")
        self.client.delete(url)
        self.assertEqual(self.points(), 100)

    def test_points_payment_rules(self):
        self.adjust(15)
        order = self.order()
        self.assertIn("only 15 points", str(self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=20).data))
        self.assertEqual(self.points(), 15)
        self.assertIn("loyalty_points", self.pay(order, payment_method="LOYALTY_POINTS").data)
        self.assertIn("loyalty_points", self.pay(order, amount="5.00", payment_method="CASH", loyalty_points=10).data)
        self.assertIn("amount", self.pay(order, payment_method="CASH").data)
        self.assertIn("order_id", self.pay(self.order(customer=False), payment_method="LOYALTY_POINTS", loyalty_points=10).data)
        self.enable(is_enabled=False)
        self.assertIn("payment_method", self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=10).data)

    def test_customer_cannot_change_after_points_payment(self):
        self.adjust(50)
        order = self.order()
        self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=20)
        other = CustomerModel.objects.create(branch=self.branch, full_name="Other")
        response = self.client.patch(f"/api/orders/{order['id']}/", {"customer_id": str(other.pk)}, format="json")
        self.assertIn("customer_id", response.data)

    def test_deleting_order_returns_points(self):
        self.adjust(100)
        order = self.order()
        self.pay(order, payment_method="LOYALTY_POINTS", loyalty_points=40)
        self.pay(order, amount="200.00", payment_method="CASH")
        self.assertEqual(self.points(), 80)
        self.assertEqual(self.client.delete(f"/api/orders/{order['id']}/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.points(), 100)
        self.assertFalse(OrderModel.objects.filter(pk=order["id"]).exists())
        history = self.client.get(f"/api/customers/{self.customer.pk}/loyalty-transactions/").data
        self.assertEqual(history["data"][0]["order_number"], order["order_number"])
        self.assertIsNone(history["data"][0]["order_id"])

    def test_manual_adjustment_and_history(self):
        created = self.adjust(30)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.assertEqual((created.data["data"]["balance_after"], created.data["data"]["created_by_email"]), (30, "owner@example.com"))
        self.adjust(-10, note="Correction")
        self.assertIn("only 20 points", str(self.adjust(-50).data))
        self.assertIn("points", self.adjust(0).data)
        self.assertIn("note", self.client.post(f"/api/customers/{self.customer.pk}/loyalty-adjustment/", {"points": 5}, format="json").data)
        history = self.client.get(f"/api/customers/{self.customer.pk}/loyalty-transactions/").data
        self.assertEqual([(row["points"], row["balance_after"]) for row in history["data"]], [(-10, 20), (30, 30)])
        self.assertEqual(self.client.get(f"/api/customers/{self.customer.pk}/").data["data"]["loyalty_points"], 20)
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.adjust(5).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(LoyaltySettingsModel.objects.count(), 1)
