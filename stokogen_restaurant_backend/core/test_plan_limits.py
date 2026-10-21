from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management.models import IngredientModel, PurchaseOrderModel, SupplierModel, UnitModel
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant
from order_management.models import OrderModel
from users_auth.models import BusinessModel, PlanLimitModel, PlanModel, User


class PlanLimitEnforcementTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        cls.waiter = User.objects.create_user(username="waiter@example.com", email="waiter@example.com", role=User.Role.WAITER)
        cls.plan = PlanModel.objects.create(name="Starter", price="10.00", plan_order_id=1)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant", plan=cls.plan)
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.warehouse = WarehouseModel.objects.create(name="Store", branch=cls.branch)
        cls.category = MenuCategory.objects.create(branch=cls.branch, name="Mains")
        cls.item = MenuItem.objects.create(category=cls.category, name="Tea", sku="TEA", preparation_time=1)
        MenuItemVariant.objects.create(food_item=cls.item, name="Cup", sku="TEA-CUP", base_price="10.00", is_default=True)
        cls.supplier = SupplierModel.objects.create(business=cls.business, name="Farm")
        unit = UnitModel.objects.create(business=cls.business, name="Kilogram", short_name="kg")
        cls.ingredient = IngredientModel.objects.create(business=cls.business, unit=unit, name="Rice", sku="RICE")

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def limit(self, code, value):
        PlanLimitModel.objects.update_or_create(plan=self.plan, code=code, defaults={"label": code, "limit_value": value})

    def create_product(self, sku):
        return self.client.post("/api/menu-items/", {
            "category_id": str(self.category.pk), "name": f"Item {sku}", "sku": sku, "preparation_time": 5,
        }, format="json")

    def create_order(self):
        return self.client.post("/api/orders/", {
            "branch_id": str(self.branch.pk), "order_type": "TAKEAWAY", "items": [{"menu_item_id": str(self.item.pk), "quantity": 1}],
        }, format="json")

    def create_purchase_order(self):
        return self.client.post("/api/purchase-orders/", {
            "branch_id": str(self.branch.pk), "warehouse_id": str(self.warehouse.pk), "supplier_id": str(self.supplier.pk),
            "items": [{"ingredient_id": str(self.ingredient.pk), "quantity": "1", "unit_price": "5.00"}],
        }, format="json")

    def test_product_limit_counts_active_items(self):
        self.limit("products", 2)
        self.assertEqual(self.create_product("A").status_code, status.HTTP_201_CREATED)
        blocked = self.create_product("B")
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Product limit reached", str(blocked.data["products"]))
        self.client.delete(f"/api/menu-items/{self.item.pk}/")
        self.assertEqual(self.create_product("C").status_code, status.HTTP_201_CREATED)

    def test_supplier_limit(self):
        self.limit("suppliers", 1)
        response = self.client.post("/api/suppliers/", {"name": "Second Farm"}, format="json")
        self.assertIn("suppliers", response.data)
        self.limit("suppliers", None)
        self.assertEqual(self.client.post("/api/suppliers/", {"name": "Second Farm"}, format="json").status_code, status.HTTP_201_CREATED)

    def test_sales_limit_is_monthly(self):
        self.limit("sales", 1)
        self.assertEqual(self.create_order().status_code, status.HTTP_201_CREATED)
        blocked = self.create_order()
        self.assertIn("Monthly sales limit reached", str(blocked.data["sales"]))
        self.assertEqual(OrderModel.objects.count(), 1)
        OrderModel.objects.update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(self.create_order().status_code, status.HTTP_201_CREATED)

    def test_purchase_order_limit_is_monthly(self):
        self.limit("purchase_orders", 1)
        self.assertEqual(self.create_purchase_order().status_code, status.HTTP_201_CREATED)
        self.assertIn("purchase_orders", self.create_purchase_order().data)
        PurchaseOrderModel.objects.update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(self.create_purchase_order().status_code, status.HTTP_201_CREATED)

    def test_no_plan_means_unlimited(self):
        self.limit("products", 0)
        BusinessModel.objects.filter(pk=self.business.pk).update(plan=None)
        self.assertEqual(self.create_product("FREE").status_code, status.HTTP_201_CREATED)

    def test_usage_endpoint(self):
        self.limit("products", 3)
        self.limit("sales", 1)
        self.create_order()
        response = self.client.get("/api/subscriptions/usage/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["plan"]["name"], "Starter")
        rows = {row["code"]: row for row in response.data["limits"]}
        self.assertEqual(len(rows), 8)
        self.assertEqual({k: rows["products"][k] for k in ("used", "limit", "remaining", "reached", "period")},
                         {"used": 1, "limit": 3, "remaining": 2, "reached": False, "period": "total"})
        self.assertEqual({k: rows["sales"][k] for k in ("used", "limit", "remaining", "reached", "period")},
                         {"used": 1, "limit": 1, "remaining": 0, "reached": True, "period": "month"})
        self.assertEqual((rows["suppliers"]["used"], rows["suppliers"]["limit"], rows["suppliers"]["remaining"]), (1, None, None))

        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self.client.get("/api/subscriptions/usage/").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(f"/api/subscriptions/usage/?business_id={self.business.pk}").data["business_id"], str(self.business.pk))
        self.client.force_authenticate(self.waiter)
        self.assertEqual(self.client.get("/api/subscriptions/usage/").status_code, status.HTTP_403_FORBIDDEN)
