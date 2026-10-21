from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management.models import IngredientModel, SupplierModel, SupplierPaymentModel, UnitModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


class SupplierPaymentAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        BusinessModel.objects.create(owner=cls.other_owner, name="Other")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.second = BranchModel.objects.create(name="Second", business=cls.business)
        cls.warehouse = WarehouseModel.objects.create(name="Store", branch=cls.branch)
        cls.second_warehouse = WarehouseModel.objects.create(name="Store 2", branch=cls.second)
        cls.manager = cls.staff("manager@example.com", User.Role.MANAGER)
        cls.waiter = cls.staff("waiter@example.com", User.Role.WAITER)
        unit = UnitModel.objects.create(business=cls.business, name="Kilogram", short_name="kg")
        cls.ingredient = IngredientModel.objects.create(business=cls.business, unit=unit, name="Rice", sku="RICE")

    @classmethod
    def staff(cls, email, role):
        user = User.objects.create_user(username=email, email=email, role=role)
        StaffModel.objects.create(user=user, business=cls.business, branch=cls.branch, full_name=email, email=email,
                                  join_date="2026-01-01", role=role)
        return user

    def setUp(self):
        self.client.force_authenticate(self.owner)
        self.supplier = SupplierModel.objects.create(business=self.business, name="Farm", opening_balance="100.00", current_balance="100.00")
        self.other_supplier = SupplierModel.objects.create(business=self.business, name="Mill")

    def balance(self):
        self.supplier.refresh_from_db()
        return str(self.supplier.current_balance)

    def create_po(self, status_value="ORDERED", quantity="10", branch=None, warehouse=None, **extra):
        payload = {
            "branch_id": str((branch or self.branch).pk), "warehouse_id": str((warehouse or self.warehouse).pk),
            "supplier_id": str(self.supplier.pk), "status": status_value, "tax_amount": "5.00",
            "items": [{"ingredient_id": str(self.ingredient.pk), "quantity": quantity, "unit_price": "5.00"}], **extra,
        }
        return self.client.post("/api/purchase-orders/", payload, format="json")

    def pay(self, amount, po=None, supplier=None, **extra):
        payload = {"amount": amount, "payment_method": "BANK_TRANSFER", **extra}
        if po:
            payload["purchase_order_id"] = po["id"]
        if supplier:
            payload["supplier_id"] = str(supplier.pk)
        return self.client.post("/api/supplier-payments/", payload, format="json")

    def test_payments_update_purchase_order_and_supplier_balance(self):
        draft = self.create_po("DRAFT").data["data"]
        self.assertEqual(self.balance(), "100.00")
        self.assertIn("purchase_order_id", self.pay("10.00", draft).data)
        self.client.patch(f"/api/purchase-orders/{draft['id']}/", {"status": "ORDERED"}, format="json")
        self.assertEqual(self.balance(), "155.00")

        first = self.pay("20.00", draft, transaction_reference="TRX-1")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertTrue(first.data["data"]["payment_number"].startswith("SPY-"))
        self.assertEqual(first.data["data"]["supplier"]["name"], "Farm")
        po = self.client.get(f"/api/purchase-orders/{draft['id']}/").data["data"]
        self.assertEqual((po["paid_amount"], po["payment_status"]), ("20.00", "PARTIAL"))
        self.assertEqual(self.balance(), "135.00")
        self.assertIn("35.00 due", str(self.pay("40.00", draft).data))
        self.assertEqual(self.pay("35.00", draft).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.client.get(f"/api/purchase-orders/{draft['id']}/").data["data"]["payment_status"], "PAID")
        self.assertEqual(self.balance(), "100.00")

        self.assertEqual(self.pay("30.00", supplier=self.supplier).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.balance(), "70.00")
        self.assertIn("70.00 owed", str(self.pay("200.00", supplier=self.supplier).data))
        self.assertIn("supplier_id", self.pay("5.00", draft, supplier=self.other_supplier).data)
        self.assertIn("supplier_id", self.pay("5.00").data)
        self.assertIn("amount", self.pay("0", supplier=self.supplier).data)

    def test_paid_amount_on_purchase_order(self):
        created = self.create_po(paid_amount="10.00")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        po = created.data["data"]
        self.assertEqual((po["paid_amount"], po["payment_status"]), ("10.00", "PARTIAL"))
        self.assertEqual(SupplierPaymentModel.objects.get().payment_method, "OTHER")
        self.assertEqual(self.balance(), "145.00")
        self.assertIn("paid_amount", self.create_po("DRAFT", paid_amount="5.00").data)
        self.assertIn("paid_amount", self.create_po(paid_amount="999.00").data)
        self.assertIn("paid_amount", self.client.patch(f"/api/purchase-orders/{po['id']}/", {"paid_amount": "20.00"}, format="json").data)

    def test_paid_purchase_order_is_protected_until_payments_are_voided(self):
        po = self.create_po().data["data"]
        payment = self.pay("30.00", po).data["data"]
        url = f"/api/purchase-orders/{po['id']}/"
        self.assertIn("supplier_id", self.client.patch(url, {"supplier_id": str(self.other_supplier.pk)}, format="json").data)
        self.assertIn("status", self.client.patch(url, {"status": "CANCELLED"}, format="json").data)
        smaller = {"items": [{"ingredient_id": str(self.ingredient.pk), "quantity": "2", "unit_price": "5.00"}]}
        self.assertIn("subtotal", self.client.patch(url, smaller, format="json").data)
        bigger = {"items": [{"ingredient_id": str(self.ingredient.pk), "quantity": "20", "unit_price": "5.00"}]}
        self.assertEqual(self.client.patch(url, bigger, format="json").status_code, status.HTTP_200_OK)
        self.assertEqual(self.balance(), "175.00")
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_400_BAD_REQUEST)

        void_url = f"/api/supplier-payments/{payment['id']}/void/"
        self.assertIn("reason", self.client.post(void_url, {}, format="json").data)
        voided = self.client.post(void_url, {"reason": "Bank bounced"}, format="json")
        self.assertEqual(voided.status_code, status.HTTP_200_OK, voided.data)
        self.assertEqual((voided.data["data"]["status"], voided.data["data"]["voided_by_email"]), ("VOID", "owner@example.com"))
        self.assertEqual(self.balance(), "205.00")
        self.assertEqual(self.client.get(url).data["data"]["payment_status"], "UNPAID")
        self.assertIn("status", self.client.post(void_url, {"reason": "again"}, format="json").data)
        self.assertEqual(self.client.patch(url, {"status": "CANCELLED"}, format="json").status_code, status.HTTP_200_OK)
        self.assertEqual(self.balance(), "100.00")

    def test_deleting_unpaid_purchase_order_updates_balance(self):
        po = self.create_po().data["data"]
        self.assertEqual(self.balance(), "155.00")
        self.assertEqual(self.client.delete(f"/api/purchase-orders/{po['id']}/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.balance(), "100.00")

    def test_payment_permissions_and_scope(self):
        main_po = self.create_po().data["data"]
        second_po = self.create_po(branch=self.second, warehouse=self.second_warehouse).data["data"]
        self.pay("5.00", second_po)
        self.pay("5.00", supplier=self.supplier)

        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.pay("5.00", main_po).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.pay("5.00", main_po).status_code, status.HTTP_201_CREATED)
        self.assertIn("purchase_order_id", self.pay("5.00", supplier=self.supplier).data)
        self.assertEqual(self.pay("5.00", second_po).status_code, status.HTTP_400_BAD_REQUEST)
        listed = self.client.get("/api/supplier-payments/")
        self.assertEqual([row["purchase_order"]["id"] for row in listed.data["data"]], [main_po["id"]])
        payment_url = f"/api/supplier-payments/{listed.data['data'][0]['id']}/"
        self.assertEqual(self.client.patch(payment_url, {"note": "x"}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete(payment_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get("/api/supplier-payments/").data["count"], 3)
        self.assertEqual(self.client.get(f"/api/supplier-payments/?purchase_order_id={main_po['id']}").data["count"], 1)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/supplier-payments/").data["count"], 0)

    def test_supplier_statement(self):
        first = self.create_po(purchase_date="2026-10-01").data["data"]
        self.create_po(quantity="2", purchase_date="2026-10-10")
        self.create_po("DRAFT", purchase_date="2026-10-11")
        self.pay("50.00", first, payment_date="2026-10-05")
        void = self.pay("5.00", supplier=self.supplier, payment_date="2026-10-06").data["data"]
        self.client.post(f"/api/supplier-payments/{void['id']}/void/", {"reason": "Duplicate"}, format="json")

        full = self.client.get(f"/api/suppliers/{self.supplier.pk}/statement/").data["data"]
        self.assertEqual([(row["type"], row["debit"], row["credit"], row["balance"]) for row in full["entries"]], [
            ("PURCHASE", "55.00", "0.00", "155.00"),
            ("PAYMENT", "0.00", "50.00", "105.00"),
            ("PURCHASE", "15.00", "0.00", "120.00"),
        ])
        self.assertEqual((full["opening_balance"], full["closing_balance"]), ("100.00", self.balance()))

        later = self.client.get(f"/api/suppliers/{self.supplier.pk}/statement/?date_from=2026-10-05&date_to=2026-10-09").data["data"]
        self.assertEqual((later["opening_balance"], later["total_payments"], later["closing_balance"]), ("155.00", "50.00", "105.00"))
        self.assertEqual(len(later["entries"]), 1)
        self.assertEqual(self.client.get(f"/api/suppliers/{self.supplier.pk}/statement/?date_from=2026-10-09&date_to=2026-10-01").status_code, 400)
        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.client.get(f"/api/suppliers/{self.supplier.pk}/statement/").status_code, status.HTTP_403_FORBIDDEN)

    def test_opening_balance_change_recalculates_balance(self):
        self.create_po()
        self.client.patch(f"/api/suppliers/{self.supplier.pk}/", {"opening_balance": "0.00"}, format="json")
        self.assertEqual(self.balance(), "55.00")
