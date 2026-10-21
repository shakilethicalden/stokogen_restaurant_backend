from django.core import mail
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from order_management import tests as order_tests
from order_management.models import CustomerModel


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReceiptAPITests(APITestCase):
    setUpTestData = classmethod(order_tests.CustomerAndReservationAPITests.setUpTestData.__func__)
    base_order_payload = order_tests.CustomerAndReservationAPITests.order_payload

    def setUp(self):
        self.client.force_authenticate(self.owner)
        self.business.currency = "BDT"
        self.business.save()
        self.branch.time_zone = "Asia/Dhaka"
        self.branch.address = "1 Food Street"
        self.branch.save()
        self.customer = CustomerModel.objects.create(branch=self.branch, full_name="Rina", email="rina@example.com")
        payload = self.base_order_payload(self.customer, order_type="TAKEAWAY", table_ids=[], paid_amount="0.00")
        response = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.order = response.data["data"]
        self.url = f"/api/orders/{self.order['id']}/receipt/"

    def test_receipt_data(self):
        self.client.post("/api/payments/", {"order_id": self.order["id"], "amount": "200.00", "payment_method": "CASH"}, format="json")
        receipt = self.client.get(self.url).data["data"]
        self.assertEqual(receipt["receipt_number"], self.order["order_number"])
        self.assertEqual((receipt["business"]["name"], receipt["branch"]["address"]), ("Restaurant", "1 Food Street"))
        self.assertEqual(receipt["time_zone"], "Asia/Dhaka")
        self.assertEqual(receipt["currency"], {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"})
        self.assertTrue(receipt["ordered_at"].endswith("+06:00"))
        self.assertEqual(receipt["customer"]["name"], "Rina")
        item = receipt["items"][0]
        self.assertEqual((item["name"], item["quantity"], item["addons"][0]["name"]), ("Burger - Regular", 2, "Cheese"))
        self.assertEqual((receipt["subtotal"], receipt["total"], receipt["paid_amount"], receipt["due_amount"]),
                         ("220.00", "220.00", "200.00", "20.00"))
        self.assertEqual([(p["method"], p["amount"]) for p in receipt["payments"]], [("CASH", "200.00")])
        self.assertEqual(receipt["payment_status"], "PARTIAL")

    def test_print_page(self):
        response = self.client.get(self.url + "print/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/html; charset=utf-8")
        html = response.content.decode()
        self.assertIn(self.order["order_number"], html)
        self.assertIn("2 x Burger - Regular", html)
        self.assertIn("+ Cheese", html)
        self.assertIn("Total (BDT)", html)

    def test_email_receipt(self):
        response = self.client.post(self.url + "email/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(mail.outbox[-1].to, ["rina@example.com"])
        self.assertIn(self.order["order_number"], mail.outbox[-1].subject)
        self.assertEqual(mail.outbox[-1].alternatives[0].mimetype, "text/html")

        self.client.post(self.url + "email/", {"email": "other@example.com"}, format="json")
        self.assertEqual(mail.outbox[-1].to, ["other@example.com"])

        self.customer.email = None
        self.customer.save()
        self.assertIn("email", self.client.post(self.url + "email/", {}, format="json").data)

    def test_receipt_scope(self):
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.url + "print/").status_code, status.HTTP_404_NOT_FOUND)
