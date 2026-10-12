from decimal import Decimal

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management.models import (
    IngredientStockModel,
    PurchaseOrderItemModel,
    PurchaseOrderModel,
    StockMovementModel,
)
from users_auth.models import BusinessModel, User


class InventoryPurchasingAPITestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username="owner@example.com",
            email="owner@example.com",
            password="12345678",
            role=User.Role.BUSINESS_ADMIN,
        )
        self.super_admin = User.objects.create_user(
            username="super@example.com",
            email="super@example.com",
            password="12345678",
            role=User.Role.SUPER_ADMIN,
        )
        self.business = BusinessModel.objects.create(
            owner=self.owner,
            name="Demo Restaurant",
            contact_person="Owner",
            address="42 Food Street",
            phone_number="01700000001",
            email="business@example.com",
        )
        self.branch = BranchModel.objects.create(name="Main Branch", business=self.business)
        self.branch_two = BranchModel.objects.create(name="Airport Branch", business=self.business)
        self.warehouse = WarehouseModel.objects.create(name="Main Store", branch=self.branch, is_default_sale_warehouse=True)
        self.warehouse_two = WarehouseModel.objects.create(name="Airport Store", branch=self.branch_two, is_default_sale_warehouse=True)
        self.client.force_authenticate(self.owner)

    def _post(self, url, data):
        return self.client.post(url, data, format="json")

    def _data(self, response):
        return response.data["data"]

    def _create_catalog(self):
        unit_response = self._post("/api/ingredient-units/", {"name": "Kilogram", "short_name": "kg"})
        self.assertEqual(unit_response.status_code, status.HTTP_201_CREATED, unit_response.data)
        unit = self._data(unit_response)

        supplier_response = self._post(
            "/api/suppliers/",
            {"name": "Fresh Supplier", "contact_person": "Rahim", "phone": "01700000002", "opening_balance": "10.00"},
        )
        self.assertEqual(supplier_response.status_code, status.HTTP_201_CREATED, supplier_response.data)
        supplier = self._data(supplier_response)
        self.assertEqual(supplier["current_balance"], "10.00")

        category_response = self._post("/api/ingredient-categories/", {"name": "Vegetables"})
        self.assertEqual(category_response.status_code, status.HTTP_201_CREATED, category_response.data)
        category = self._data(category_response)

        ingredient_response = self._post(
            "/api/ingredients/",
            {
                "category_id": category["id"],
                "unit_id": unit["id"],
                "name": "Potato",
                "sku": "POT-001",
                "cost_per_unit": "5.00",
                "reorder_level": "2.000",
            },
        )
        self.assertEqual(ingredient_response.status_code, status.HTTP_201_CREATED, ingredient_response.data)
        return supplier, self._data(ingredient_response)

    def test_purchase_receive_and_stock_flow(self):
        supplier, ingredient = self._create_catalog()

        po_response = self._post(
            "/api/purchase-orders/",
            {
                "branch_id": str(self.branch.id),
                "warehouse_id": str(self.warehouse.id),
                "supplier_id": supplier["id"],
                "status": "ORDERED",
                "items": [{"ingredient_id": ingredient["id"], "quantity": "10.000", "unit_price": "5.00"}],
            },
        )
        self.assertEqual(po_response.status_code, status.HTTP_201_CREATED, po_response.data)
        po = self._data(po_response)
        self.assertTrue(po["purchase_number"].startswith("PUR-"))
        self.assertEqual(po["subtotal"], "50.00")
        purchase_item_id = po["items"][0]["id"]

        grn_response = self._post(
            "/api/goods-received/",
            {
                "purchase_ref_id": po["id"],
                "items": [{"purchase_item_id": purchase_item_id, "received_quantity": "6.000", "purchase_price": "5.00"}],
            },
        )
        self.assertEqual(grn_response.status_code, status.HTTP_201_CREATED, grn_response.data)
        self.assertTrue(self._data(grn_response)["grn_no"].startswith("GRN-"))

        stock_obj = IngredientStockModel.objects.get(branch=self.branch, warehouse=self.warehouse, ingredient_id=ingredient["id"])
        self.assertEqual(stock_obj.quantity, Decimal("6.000"))
        purchase_item = PurchaseOrderItemModel.objects.get(pk=purchase_item_id)
        self.assertEqual(purchase_item.received_quantity, Decimal("6.000"))
        self.assertEqual(purchase_item.purchase_order.status, PurchaseOrderModel.Status.PARTIAL_RECEIVED)

        complete_response = self._post(
            "/api/goods-received/",
            {
                "purchase_ref_id": po["id"],
                "items": [{"purchase_item_id": purchase_item_id, "received_quantity": "4.000", "purchase_price": "5.00"}],
            },
        )
        self.assertEqual(complete_response.status_code, status.HTTP_201_CREATED, complete_response.data)
        stock_obj.refresh_from_db()
        purchase_item.purchase_order.refresh_from_db()
        self.assertEqual(stock_obj.quantity, Decimal("10.000"))
        self.assertEqual(purchase_item.purchase_order.status, PurchaseOrderModel.Status.RECEIVED)

    def test_consumption_wastage_and_branch_transfer_decrease_stock(self):
        _, ingredient = self._create_catalog()
        IngredientStockModel.objects.create(
            branch=self.branch,
            warehouse=self.warehouse,
            ingredient_id=ingredient["id"],
            quantity=Decimal("10.000"),
            avg_cost=Decimal("5.00"),
            last_purchase_price=Decimal("5.00"),
        )

        consumption_response = self._post(
            "/api/inventory-consumptions/",
            {
                "branch_id": str(self.branch.id),
                "warehouse_id": str(self.warehouse.id),
                "ingredient_id": ingredient["id"],
                "quantity": "2.000",
                "note": "Kitchen production",
            },
        )
        self.assertEqual(consumption_response.status_code, status.HTTP_201_CREATED, consumption_response.data)

        wastage_response = self._post(
            "/api/kitchen-wastages/",
            {
                "branch_id": str(self.branch.id),
                "warehouse_id": str(self.warehouse.id),
                "ingredient_id": ingredient["id"],
                "quantity": "1.000",
                "reason": "Spoiled",
            },
        )
        self.assertEqual(wastage_response.status_code, status.HTTP_201_CREATED, wastage_response.data)

        transfer_response = self._post(
            "/api/branch-transfers/",
            {
                "from_branch_id": str(self.branch.id),
                "from_warehouse_id": str(self.warehouse.id),
                "to_branch_id": str(self.branch_two.id),
                "to_warehouse_id": str(self.warehouse_two.id),
                "status": "COMPLETED",
                "items": [{"ingredient_id": ingredient["id"], "quantity": "3.000"}],
            },
        )
        self.assertEqual(transfer_response.status_code, status.HTTP_201_CREATED, transfer_response.data)
        self.assertTrue(self._data(transfer_response)["transfer_no"].startswith("TRF-"))

        source_stock = IngredientStockModel.objects.get(branch=self.branch, warehouse=self.warehouse, ingredient_id=ingredient["id"])
        destination_stock = IngredientStockModel.objects.get(branch=self.branch_two, warehouse=self.warehouse_two, ingredient_id=ingredient["id"])
        self.assertEqual(source_stock.quantity, Decimal("4.000"))
        self.assertEqual(destination_stock.quantity, Decimal("3.000"))
        self.assertEqual(StockMovementModel.objects.filter(movement_type=StockMovementModel.MovementType.TRANSFER_OUT).count(), 1)
        self.assertEqual(StockMovementModel.objects.filter(movement_type=StockMovementModel.MovementType.TRANSFER_IN).count(), 1)

    def test_insufficient_stock_is_rejected(self):
        _, ingredient = self._create_catalog()

        response = self._post(
            "/api/inventory-consumptions/",
            {
                "branch_id": str(self.branch.id),
                "warehouse_id": str(self.warehouse.id),
                "ingredient_id": ingredient["id"],
                "quantity": "1.000",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_super_admin_cannot_create_inventory_records(self):
        self.client.force_authenticate(self.super_admin)

        response = self._post("/api/ingredient-units/", {"name": "Piece", "short_name": "pc"})

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
