from decimal import Decimal
from unittest import mock

from django.db import transaction
from rest_framework import status
from rest_framework.test import APITransactionTestCase

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management import serializers as inventory_serializers
from inventory_purchasing_management import stock as stock_module
from inventory_purchasing_management.models import IngredientModel, IngredientStockModel, UnitModel
from users_auth.models import BusinessModel, User


class StockLockingTests(APITransactionTestCase):
    """get_stock() uses select_for_update(), which PostgreSQL rejects outside a transaction.

    SQLite ignores row locks and TestCase wraps every test in a transaction, so this is checked here directly:
    a TransactionTestCase has no surrounding transaction, and every get_stock() call must open its own.
    """

    def setUp(self):
        self.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        business = BusinessModel.objects.create(owner=self.owner, name="Restaurant")
        self.branch = BranchModel.objects.create(name="Main", business=business)
        self.warehouse = WarehouseModel.objects.create(name="Store", branch=self.branch, is_default_sale_warehouse=True)
        unit = UnitModel.objects.create(business=business, name="Piece", short_name="pc")
        self.bun = IngredientModel.objects.create(business=business, unit=unit, name="Bun", sku="BUN", cost_per_unit="3.00")
        IngredientStockModel.objects.create(branch=self.branch, warehouse=self.warehouse, ingredient=self.bun,
                                            quantity="10", avg_cost="2.50", last_purchase_price="2.50")
        self.client.force_authenticate(self.owner)

    def checked_get_stock(self, *args):
        self.assertTrue(transaction.get_connection().in_atomic_block, "get_stock() called outside a transaction")
        return self.real_get_stock(*args)

    def post(self, url, **extra):
        self.real_get_stock = stock_module.get_stock
        payload = {"branch_id": str(self.branch.pk), "warehouse_id": str(self.warehouse.pk), "ingredient_id": str(self.bun.pk),
                   "quantity": "4", **extra}
        with mock.patch.object(inventory_serializers, "get_stock", self.checked_get_stock), \
                mock.patch.object(stock_module, "get_stock", self.checked_get_stock):
            return self.client.post(url, payload, format="json")

    def test_side_effect_failures_after_commit_do_not_return_500(self):
        """The low-stock email and the live update run after the commit; their failures must not fail the request."""
        IngredientModel.objects.filter(pk=self.bun.pk).update(reorder_level="8")
        self.real_get_stock = stock_module.get_stock
        payload = {"branch_id": str(self.branch.pk), "warehouse_id": str(self.warehouse.pk), "ingredient_id": str(self.bun.pk),
                   "quantity": "4"}
        with mock.patch("inventory_purchasing_management.alerts.send_branded_email", side_effect=ConnectionError("SMTP down")) as email, \
                mock.patch("realtime.events.get_channel_layer", side_effect=ConnectionError("Redis down")):
            response = self.client.post("/api/inventory-consumptions/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(email.called, "The low-stock email was attempted")
        self.assertEqual(IngredientStockModel.objects.get(ingredient=self.bun).quantity, Decimal("6.000"))

    def test_consumption_and_wastage_lock_stock_inside_a_transaction(self):
        used = self.post("/api/inventory-consumptions/", note="Lunch prep")
        self.assertEqual(used.status_code, status.HTTP_201_CREATED, used.data)
        self.assertEqual(used.data["data"]["unit_cost"], "2.50")
        wasted = self.post("/api/kitchen-wastages/", reason="Burnt")
        self.assertEqual(wasted.status_code, status.HTTP_201_CREATED, wasted.data)
        self.assertEqual(IngredientStockModel.objects.get(ingredient=self.bun).quantity, Decimal("2.000"))
