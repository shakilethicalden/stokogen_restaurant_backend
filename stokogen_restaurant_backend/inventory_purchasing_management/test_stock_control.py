from decimal import Decimal

from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management.models import (
    BranchTransferModel,
    GoodsReceivedModel,
    IngredientModel,
    IngredientStockModel,
    InventoryConsumptionModel,
    KitchenWastageModel,
    PurchaseOrderModel,
    StockAdjustmentModel,
    StockMovementModel,
    SupplierModel,
    UnitModel,
)
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


class StockControlAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        BusinessModel.objects.create(owner=cls.other_owner, name="Other")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.waiter = cls.staff("waiter@example.com", User.Role.WAITER)
        cls.storekeeper = cls.staff("store@example.com", User.Role.INVENTORY_MANAGER)
        manager = StaffModel.objects.create(business=cls.business, branch=cls.branch, full_name="Manager",
                                            email="manager@example.com", join_date="2026-01-01", role="MANAGER")
        incharge = StaffModel.objects.create(business=cls.business, branch=cls.branch, full_name="Incharge",
                                             email="incharge@example.com", join_date="2026-01-01", role="WAREHOUSE_INCHARGE")
        cls.branch.branch_manager = manager
        cls.branch.save()
        cls.warehouse = WarehouseModel.objects.create(name="Store", branch=cls.branch, warehouse_incharge=incharge,
                                                      is_default_sale_warehouse=True)
        cls.unit = UnitModel.objects.create(business=cls.business, name="Piece", short_name="pc")
        cls.bun = IngredientModel.objects.create(business=cls.business, unit=cls.unit, name="Bun", sku="BUN",
                                                 reorder_level="5", cost_per_unit="3.00")

    @classmethod
    def staff(cls, email, role):
        user = User.objects.create_user(username=email, email=email, role=role)
        StaffModel.objects.create(user=user, business=cls.business, branch=cls.branch, full_name=email, email=email,
                                  join_date="2026-01-01", role=role)
        return user

    def setUp(self):
        self.client.force_authenticate(self.owner)
        IngredientStockModel.objects.create(branch=self.branch, warehouse=self.warehouse, ingredient=self.bun,
                                            quantity="10", avg_cost="2.00", last_purchase_price="2.00")

    def stock(self):
        return IngredientStockModel.objects.get(ingredient=self.bun)

    def adjust(self, adjustment_type, quantity, reason="COUNT_CORRECTION", **extra):
        payload = {"branch_id": str(self.branch.pk), "warehouse_id": str(self.warehouse.pk), "ingredient_id": str(self.bun.pk),
                   "adjustment_type": adjustment_type, "quantity": quantity, "reason": reason, **extra}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/api/stock-adjustments/", payload, format="json")

    def test_add_adjustment_values_stock_at_given_cost(self):
        response = self.adjust("ADD", "5", reason="FOUND", unit_cost="4.00", note="Found in cold room")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data["data"]
        self.assertEqual((data["previous_quantity"], data["new_quantity"], data["difference"]), ("10.000", "15.000", "5.000"))
        stock = self.stock()
        self.assertEqual(stock.quantity, Decimal("15.000"))
        self.assertEqual(stock.avg_cost, Decimal("2.67"))
        self.assertEqual(stock.last_purchase_price, Decimal("2.00"))
        movement = StockMovementModel.objects.get(reference_id=data["id"])
        self.assertEqual((movement.movement_type, movement.quantity, movement.note), ("ADJUSTMENT_IN", Decimal("5.000"), "Found in cold room"))

    def test_remove_and_count_adjustments_with_low_stock_alert(self):
        self.assertEqual(self.adjust("REMOVE", "3", reason="DAMAGED").status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.stock().quantity, Decimal("7.000"))
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn("quantity", self.adjust("REMOVE", "100").data)
        counted = self.adjust("SET", "4")
        self.assertEqual(counted.data["data"]["difference"], "-3.000")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ["incharge@example.com", "manager@example.com", "owner@example.com"])
        self.assertIn("Bun", mail.outbox[0].subject)
        self.assertEqual(self.adjust("SET", "3").status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1, "Already below the reorder level, so no repeat alert.")
        self.assertIn("nothing to adjust", str(self.adjust("SET", "3").data))
        self.assertEqual(self.adjust("SET", "0").status_code, status.HTTP_201_CREATED)
        self.assertIn("unit_cost", self.adjust("REMOVE", "1", unit_cost="2.00").data)
        self.assertIn("quantity", self.adjust("ADD", "0").data)
        self.assertIn("reason", self.adjust("ADD", "1", reason="BAD").data)
        self.assertEqual(list(StockMovementModel.objects.order_by("created_at").values_list("movement_type", flat=True)),
                         ["ADJUSTMENT_OUT"] * 4)

    @override_settings(LOW_STOCK_EMAIL_ALERTS=False)
    def test_alerts_can_be_turned_off(self):
        self.adjust("SET", "1")
        self.assertEqual(len(mail.outbox), 0)

    def test_adjustment_permissions_and_history_is_immutable(self):
        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.adjust("ADD", "1").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.storekeeper)
        created = self.adjust("ADD", "1")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        url = f"/api/stock-adjustments/{created.data['data']['id']}/"
        self.assertEqual(self.client.patch(url, {"note": "x"}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get("/api/stock-adjustments/?reason=COUNT_CORRECTION").data["count"], 1)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/stock-adjustments/").data["count"], 0)
        self.assertEqual(self.adjust("ADD", "1").status_code, status.HTTP_400_BAD_REQUEST)

    def test_stock_movement_history(self):
        self.adjust("ADD", "2")
        self.adjust("REMOVE", "1")
        response = self.client.get("/api/stock-movements/")
        self.assertEqual(response.data["count"], 2)
        row = response.data["data"][0]
        self.assertEqual((row["movement_type"], row["quantity"], row["value"]), ("ADJUSTMENT_OUT", "-1.000", "-2.00"))
        self.assertEqual((row["ingredient"]["name"], row["ingredient"]["unit"], row["created_by_email"]), ("Bun", "pc", "owner@example.com"))
        self.assertEqual(self.client.get("/api/stock-movements/?movement_type=ADJUSTMENT_IN").data["count"], 1)
        today = timezone.localdate()
        self.assertEqual(self.client.get(f"/api/stock-movements/?date_from={today}&date_to={today}").data["count"], 2)
        self.assertEqual(self.client.get("/api/stock-movements/?date_from=2020-01-01&date_to=2020-01-02").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/stock-movements/?date_from={today}&date_to=2020-01-01").status_code, 400)
        self.assertEqual(self.client.post("/api/stock-movements/", {}).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/stock-movements/").data["count"], 0)

    def test_low_stock_list_and_flag(self):
        patty = IngredientModel.objects.create(business=self.business, unit=self.unit, name="Patty", sku="PATTY", reorder_level="0")
        IngredientStockModel.objects.create(branch=self.branch, warehouse=self.warehouse, ingredient=patty, quantity="0")
        self.assertEqual(self.client.get("/api/ingredient-stocks/low-stock/").data["count"], 0)
        self.adjust("SET", "5")
        low = self.client.get("/api/ingredient-stocks/low-stock/")
        self.assertEqual([row["ingredient"]["name"] for row in low.data["data"]], ["Bun"])
        self.assertTrue(low.data["data"][0]["is_low_stock"])
        self.assertEqual(self.client.get("/api/ingredient-stocks/?low_stock=true").data["count"], 1)
        self.assertEqual(self.client.get("/api/ingredient-stocks/?low_stock=false").data["count"], 2)

    def test_stock_records_cannot_be_edited_or_deleted(self):
        supplier = SupplierModel.objects.create(business=self.business, name="Farm")
        po = PurchaseOrderModel.objects.create(business=self.business, purchase_number="PUR-1", branch=self.branch,
                                               warehouse=self.warehouse, supplier=supplier)
        grn = GoodsReceivedModel.objects.create(business=self.business, grn_no="GRN-1", purchase_ref=po, branch=self.branch,
                                                warehouse=self.warehouse)
        used = InventoryConsumptionModel.objects.create(branch=self.branch, warehouse=self.warehouse, ingredient=self.bun, quantity="1")
        wasted = KitchenWastageModel.objects.create(branch=self.branch, warehouse=self.warehouse, ingredient=self.bun, quantity="1")
        for url in (f"/api/goods-received/{grn.pk}/", f"/api/inventory-consumptions/{used.pk}/", f"/api/kitchen-wastages/{wasted.pk}/"):
            self.assertEqual(self.client.patch(url, {"note": "x"}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED, url)
            self.assertEqual(self.client.delete(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED, url)
            self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK, url)

        transfer = dict(business=self.business, from_branch=self.branch, from_warehouse=self.warehouse,
                        to_branch=self.branch, to_warehouse=self.warehouse)
        done = BranchTransferModel.objects.create(transfer_no="TRF-1", status="COMPLETED", **transfer)
        draft = BranchTransferModel.objects.create(transfer_no="TRF-2", status="DRAFT", **transfer)
        self.assertEqual(self.client.delete(f"/api/branch-transfers/{done.pk}/").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.delete(f"/api/branch-transfers/{draft.pk}/").status_code, status.HTTP_200_OK)
        self.assertTrue(BranchTransferModel.objects.filter(pk=done.pk).exists())
        self.assertFalse(StockAdjustmentModel.objects.exists())
