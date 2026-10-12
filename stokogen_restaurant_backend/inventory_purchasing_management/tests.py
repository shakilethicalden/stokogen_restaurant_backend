from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User
from .models import (
    GoodsReceiptModel, IngredientModel, IngredientStockModel, PurchaseModel,
    PurchasePaymentModel, StockLotModel, StockMovementModel, SupplierModel,
)


class InventoryPurchasingAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="purchasing-owner", email="purchasing-owner@example.com", role="BUSINESS_ADMIN")
        cls.other_owner = User.objects.create_user(username="other-owner", email="other-owner@example.com", role="BUSINESS_ADMIN")
        cls.super_admin = User.objects.create_user(username="super", email="super@example.com", role="SUPER_ADMIN")
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other Restaurant")
        cls.branch = BranchModel.objects.create(business=cls.business, name="Main")
        cls.second_branch = BranchModel.objects.create(business=cls.business, name="Second")
        cls.foreign_branch = BranchModel.objects.create(business=cls.other_business, name="Foreign")
        cls.warehouse = WarehouseModel.objects.create(branch=cls.branch, name="Kitchen Store")
        cls.second_warehouse = WarehouseModel.objects.create(branch=cls.second_branch, name="Second Store")
        cls.supplier = SupplierModel.objects.create(branch=cls.branch, name="Fresh Foods", payment_terms_days=7)
        cls.foreign_supplier = SupplierModel.objects.create(branch=cls.foreign_branch, name="Other Supplier")
        cls.ingredient = IngredientModel.objects.create(branch=cls.branch, name="Chicken", sku="CHICKEN", base_unit="G", is_perishable=True, reorder_level="500.000")
        cls.rice = IngredientModel.objects.create(branch=cls.branch, name="Rice", sku="RICE", base_unit="G")
        cls.manager = User.objects.create_user(username="inventory", email="inventory@example.com", role="INVENTORY_MANAGER")
        cls.staff = StaffModel.objects.create(user=cls.manager, branch=cls.branch, business=cls.business,
            full_name="Inventory Manager", email="inventory@example.com", join_date=timezone.localdate(), role="INVENTORY_MANAGER")

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def purchase_payload(self, **overrides):
        data = {"branch": str(self.branch.pk), "supplier": str(self.supplier.pk), "warehouse": str(self.warehouse.pk),
                "items": [{"ingredient": str(self.ingredient.pk), "purchase_unit": "KG", "quantity": "2.000", "unit_cost": "200.00"}]}
        data.update(overrides)
        return data

    def create_purchase(self, confirm=True, **overrides):
        response = self.client.post("/api/purchases/", self.purchase_payload(**overrides), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        if confirm:
            response = self.client.post(f'/api/purchases/{data["id"]}/confirm/')
            self.assertEqual(response.status_code, 200, response.data)
            data = response.data["data"]
        return data

    def receive(self, purchase, quantity="1.000", reference="DEL-1", **overrides):
        item = {"purchase_item": purchase["items"][0]["id"], "quantity": quantity, "batch_number": "BATCH-1",
                "expiry_date": str(timezone.localdate() + timedelta(days=7))}
        item.update(overrides)
        return self.client.post(f'/api/purchases/{purchase["id"]}/receive/', {"reference": reference, "items": [item]}, format="json")

    def test_supplier_and_ingredient_crud(self):
        response = self.client.post("/api/suppliers/", {"branch": str(self.branch.pk), "name": "Dairy", "phone": "01700000001"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        supplier_id = response.data["data"]["id"]
        self.assertEqual(self.client.patch(f"/api/suppliers/{supplier_id}/", {"payment_terms_days": 14}, format="json").status_code, 200)
        self.assertEqual(self.client.get(f"/api/suppliers/{supplier_id}/").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/suppliers/{supplier_id}/").status_code, 200)
        response = self.client.post("/api/ingredients/", {"branch": str(self.branch.pk), "name": "Milk", "sku": "milk", "base_unit": "ML"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["sku"], "MILK")
        ingredient_id = response.data["data"]["id"]
        self.assertEqual(self.client.patch(f"/api/ingredients/{ingredient_id}/", {"reorder_level": "100.000"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/ingredients/{ingredient_id}/").status_code, 200)

    def test_partial_delivery_conversion_and_full_receipt(self):
        purchase = self.create_purchase(discount_amount="10.00", tax_amount="5.00", shipping_amount="20.00")
        self.assertEqual(purchase["subtotal"], "400.00")
        self.assertEqual(purchase["total_amount"], "415.00")
        self.assertEqual(purchase["due_date"], str(timezone.localdate() + timedelta(days=7)))
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 0)
        response = self.receive(purchase, quantity="0.750")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["lots"][0]["received_quantity"], "750.000")
        stored = PurchaseModel.objects.get(pk=purchase["id"])
        self.assertEqual(stored.status, "PARTIALLY_RECEIVED")
        self.assertEqual(stored.items.get().received_quantity, Decimal("0.750"))
        self.assertEqual(self.receive(purchase, quantity="1.250", reference="DEL-2").status_code, 201)
        stored.refresh_from_db()
        self.assertEqual(stored.status, "RECEIVED")
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, Decimal("2000.000"))
        self.assertEqual(StockMovementModel.objects.count(), 2)
        self.assertEqual(self.receive(purchase, reference="DEL-3").status_code, 400)

    def test_delivery_validation_and_atomic_rollback(self):
        purchase = self.create_purchase()
        self.assertEqual(self.receive(purchase, quantity="2.001").status_code, 400)
        self.assertEqual(self.receive(purchase, expiry_date=None).status_code, 400)
        self.assertEqual(self.receive(purchase, expiry_date=str(timezone.localdate() - timedelta(days=1))).status_code, 400)
        self.assertFalse(GoodsReceiptModel.objects.exists())
        item = {"purchase_item": purchase["items"][0]["id"], "quantity": "1.500", "expiry_date": str(timezone.localdate())}
        response = self.client.post(f'/api/purchases/{purchase["id"]}/receive/', {"reference": "RETRY", "items": [item, item]}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(StockLotModel.objects.exists())
        self.assertFalse(StockMovementModel.objects.exists())
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 0)
        self.assertEqual(PurchaseModel.objects.get().items.get().received_quantity, 0)
        self.assertEqual(self.receive(purchase, reference="RETRY").status_code, 201)
        self.assertEqual(self.receive(purchase, reference="RETRY").status_code, 400)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 1000)

    def test_purchase_draft_edit_and_state_transitions(self):
        purchase = self.create_purchase(confirm=False)
        url = f'/api/purchases/{purchase["id"]}/'
        self.assertFalse(IngredientStockModel.objects.exists())
        response = self.client.patch(url, {"discount_amount": "20.00"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["total_amount"], "380.00")
        self.assertEqual(self.receive(purchase).status_code, 400)
        self.assertEqual(self.client.patch(url, {"items": [{"quantity": "2"}]}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url + "confirm/").status_code, 200)
        self.assertEqual(self.client.post(url + "confirm/").status_code, 400)
        self.assertEqual(self.client.patch(url, {"notes": "edit"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(self.client.post(url + "cancel/").status_code, 200)
        self.assertEqual(self.receive(purchase).status_code, 400)
        self.assertEqual(self.client.post(url + "confirm/").status_code, 400)
        draft = self.create_purchase(confirm=False)
        self.assertEqual(self.client.delete(f'/api/purchases/{draft["id"]}/').status_code, 200)

    def test_purchase_validation(self):
        for overrides in ({"items": []}, {"supplier": str(self.foreign_supplier.pk)}, {"warehouse": str(self.second_warehouse.pk)},
                          {"discount_amount": "401.00"}, {"tax_amount": "-1.00"}, {"due_date": "2000-01-01"}):
            response = self.client.post("/api/purchases/", self.purchase_payload(**overrides), format="json")
            self.assertEqual(response.status_code, 400, response.data)
        for change in ({"purchase_unit": "L"}, {"quantity": "0"}, {"unit_cost": "-1"}):
            data = self.purchase_payload()
            data["items"][0].update(change)
            self.assertEqual(self.client.post("/api/purchases/", data, format="json").status_code, 400)
        data = self.purchase_payload()
        data["items"] *= 2
        self.assertEqual(self.client.post("/api/purchases/", data, format="json").status_code, 400)

    def test_payments_balances_and_duplicate_protection(self):
        purchase = self.create_purchase(order_date=str(timezone.localdate() - timedelta(days=8)))
        url = f'/api/purchases/{purchase["id"]}/payments/'
        data = {"amount": "100.00", "payment_method": "BANK_TRANSFER", "reference": "BANK-1"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        data.update(amount="300.01", reference="BANK-2")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        balance = self.client.get(f"/api/suppliers/{self.supplier.pk}/balance/").data["data"]
        self.assertEqual(balance["balance_due"], "300.00")
        self.assertEqual(balance["overdue_amount"], "300.00")
        self.assertEqual(self.client.post(f'/api/purchases/{purchase["id"]}/cancel/').status_code, 400)
        data["amount"] = "300.00"
        self.assertEqual(self.client.post(url, data, format="json").status_code, 201)
        response = self.client.get(f'/api/purchases/{purchase["id"]}/').data["data"]
        self.assertEqual(response["payment_status"], "PAID")
        self.assertEqual(response["balance_due"], "0.00")
        self.assertEqual(len(response["payments"]), 2)
        payment = PurchasePaymentModel.objects.first()
        self.assertEqual(self.client.delete(f"/api/purchase-payments/{payment.pk}/").status_code, 405)

    def test_stock_usage_waste_correction_and_expiry(self):
        purchase = self.create_purchase()
        response = self.receive(purchase)
        lot_id = response.data["data"]["lots"][0]["id"]
        url = f"/api/stock-lots/{lot_id}/adjust/"
        data = {"quantity": "-400.000", "reason": "USAGE", "reference": "KITCHEN-1", "notes": "Lunch preparation"}
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        data.update(quantity="-601.000", reference="KITCHEN-2")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 600)
        StockLotModel.objects.filter(pk=lot_id).update(expiry_date=timezone.localdate() - timedelta(days=1))
        data.update(quantity="-100.000")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 400)
        stock = self.client.get("/api/ingredient-stock/?low_stock=true").data
        self.assertEqual(stock["count"], 1)
        self.assertEqual(stock["data"][0]["usable_quantity"], "0.000")
        self.assertEqual(stock["data"][0]["quantity_on_hand"], "600.000")
        data.update(reason="WASTE", reference="WASTE-1")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 201)
        data.update(reason="CORRECTION", quantity="10.000", reference="COUNT-1")
        self.assertEqual(self.client.post(url, data, format="json").status_code, 201)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 510)
        self.assertEqual(self.client.get("/api/stock-lots/?expired=true&in_stock=true").data["count"], 1)

    def test_history_protection_and_archiving(self):
        purchase = self.create_purchase()
        self.assertEqual(self.client.delete(f"/api/branches/{self.branch.pk}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/warehouses/{self.warehouse.pk}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/suppliers/{self.supplier.pk}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/ingredients/{self.ingredient.pk}/").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/ingredients/{self.ingredient.pk}/", {"base_unit": "ML"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/ingredients/{self.ingredient.pk}/", {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(f"/api/suppliers/{self.supplier.pk}/", {"branch": str(self.second_branch.pk)}, format="json").status_code, 400)
        self.assertEqual(self.receive(purchase).status_code, 201)
        receipt = GoodsReceiptModel.objects.get()
        self.assertEqual(self.client.delete(f"/api/goods-receipts/{receipt.pk}/").status_code, 405)

    def test_permissions_on_crud_and_custom_actions(self):
        purchase = self.create_purchase()
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/purchases/").data["count"], 0)
        for suffix in ("", "confirm/", "cancel/", "receive/", "payments/"):
            url = f'/api/purchases/{purchase["id"]}/{suffix}'
            response = self.client.post(url, {}, format="json") if suffix else self.client.get(url)
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.post("/api/suppliers/", {"branch": str(self.branch.pk), "name": "Invalid"}, format="json").status_code, 400)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.receive(purchase).status_code, 201)
        self.assertEqual(self.client.get("/api/suppliers/").data["count"], 1)
        self.staff.role = "WAITER"
        self.staff.save()
        self.client.force_authenticate(User.objects.get(pk=self.manager.pk))
        self.assertEqual(self.client.post(f'/api/purchases/{purchase["id"]}/cancel/').status_code, 403)
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self.client.get("/api/suppliers/").data["count"], 2)
        self.assertEqual(self.receive(purchase, reference="SUPER").status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/ingredient-stock/").status_code, 401)

    def test_staff_cannot_write_other_branch(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post("/api/ingredients/", {"branch": str(self.second_branch.pk), "name": "Sugar", "sku": "SUGAR", "base_unit": "G"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.staff.status = "inactive"
        self.staff.save()
        self.client.force_authenticate(User.objects.get(pk=self.manager.pk))
        self.assertEqual(self.client.get("/api/ingredients/").data["count"], 0)
        self.assertEqual(self.client.post("/api/purchases/", self.purchase_payload(), format="json").status_code, 403)

    def test_filters_read_endpoints_and_tenant_scope(self):
        purchase = self.create_purchase()
        self.assertEqual(self.receive(purchase).status_code, 201)
        for endpoint in ("purchases", "suppliers", "ingredients", "goods-receipts", "ingredient-stock", "stock-lots", "stock-movements", "purchase-payments"):
            self.assertEqual(self.client.get(f"/api/{endpoint}/?branch_id=bad").status_code, 400)
            response = self.client.get(f"/api/{endpoint}/?branch_id={self.branch.pk}")
            self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get("/api/purchases/?outstanding=true").data["count"], 1)
        self.assertEqual(self.client.get("/api/purchases/?date_from=invalid").status_code, 400)
        self.assertEqual(self.client.get("/api/ingredients/?is_active=invalid").status_code, 400)
        self.client.force_authenticate(self.other_owner)
        for endpoint in ("goods-receipts", "ingredient-stock", "stock-lots", "stock-movements", "purchase-payments"):
            self.assertEqual(self.client.get(f"/api/{endpoint}/").data["count"], 0)

    def test_whole_piece_quantities_and_liquid_conversion(self):
        egg = IngredientModel.objects.create(branch=self.branch, name="Egg", sku="EGG", base_unit="PIECE")
        milk = IngredientModel.objects.create(branch=self.branch, name="Milk", sku="MILK", base_unit="ML")
        items = [{"ingredient": str(egg.pk), "purchase_unit": "PIECE", "quantity": "1.5", "unit_cost": "10.00"}]
        self.assertEqual(self.client.post("/api/purchases/", self.purchase_payload(items=items), format="json").status_code, 400)
        items = [{"ingredient": str(milk.pk), "purchase_unit": "L", "quantity": "1.500", "unit_cost": "100.00"}]
        purchase = self.create_purchase(items=items)
        self.assertEqual(self.receive(purchase, quantity="1.500", expiry_date=None).status_code, 201)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 1500)

    @patch("inventory_purchasing_management.views.get_plan_limit", return_value=0)
    def test_plan_limits(self, mocked_limit):
        self.assertEqual(self.client.post("/api/purchases/", self.purchase_payload(), format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/suppliers/", {"branch": str(self.branch.pk), "name": "New"}, format="json").status_code, 400)
        self.assertFalse(PurchaseModel.objects.exists())

    def test_multiple_batches_and_foreign_purchase_line(self):
        purchase = self.create_purchase()
        other = self.create_purchase()
        row = {"purchase_item": purchase["items"][0]["id"], "quantity": "1.000", "expiry_date": str(timezone.localdate())}
        foreign_row = dict(row, purchase_item=other["items"][0]["id"])
        url = f'/api/purchases/{purchase["id"]}/receive/'
        response = self.client.post(url, {"reference": "BATCHED", "items": [row, foreign_row]}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(GoodsReceiptModel.objects.exists())
        response = self.client.post(url, {"reference": "BATCHED", "items": [row, row]}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["data"]["lots"]), 2)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 2000)
        self.assertEqual(PurchaseModel.objects.get(pk=purchase["id"]).status, "RECEIVED")
        self.assertEqual(self.client.post(f'/api/purchases/{purchase["id"]}/cancel/').status_code, 400)

    def test_invalid_payment_and_adjustment_leave_balances_unchanged(self):
        purchase = self.create_purchase(confirm=False)
        payment_url = f'/api/purchases/{purchase["id"]}/payments/'
        data = {"amount": "100.00", "payment_method": "CASH", "reference": "PAY-1"}
        self.assertEqual(self.client.post(payment_url, data, format="json").status_code, 400)
        self.client.post(f'/api/purchases/{purchase["id"]}/confirm/')
        for amount in ("0", "-1"):
            data["amount"] = amount
            self.assertEqual(self.client.post(payment_url, data, format="json").status_code, 400)
        self.assertFalse(PurchasePaymentModel.objects.exists())
        lot_id = self.receive(purchase).data["data"]["lots"][0]["id"]
        adjustment = {"quantity": "0", "reason": "CORRECTION", "reference": "COUNT", "notes": "Count"}
        url = f"/api/stock-lots/{lot_id}/adjust/"
        self.assertEqual(self.client.post(url, adjustment, format="json").status_code, 400)
        adjustment.update(quantity="1", reason="USAGE")
        self.assertEqual(self.client.post(url, adjustment, format="json").status_code, 400)
        adjustment.update(quantity="-1", notes="")
        self.assertEqual(self.client.post(url, adjustment, format="json").status_code, 400)
        self.assertEqual(IngredientStockModel.objects.get().quantity_on_hand, 1000)
