from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from inventory_purchasing_management.models import (
    IngredientModel,
    IngredientStockModel,
    RecipeIngredientModel,
    StockMovementModel,
    UnitModel,
)
from kitchen_management.models import KitchenTicketItemModel
from menu_management.models import ComboItem, ComboMeal, MenuCategory, MenuItem, MenuItemVariant
from order_management.models import OrderModel
from users_auth.models import BusinessModel, User


class RecipeStockAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.warehouse = WarehouseModel.objects.create(name="Kitchen Store", branch=cls.branch, is_default_sale_warehouse=True)
        cls.unit = UnitModel.objects.create(business=cls.business, name="Gram", short_name="g")
        cls.bun = IngredientModel.objects.create(business=cls.business, unit=cls.unit, name="Bun", sku="BUN")
        cls.patty = IngredientModel.objects.create(business=cls.business, unit=cls.unit, name="Patty", sku="PATTY")
        other_unit = UnitModel.objects.create(business=cls.other_business, name="Gram", short_name="g")
        cls.other_ingredient = IngredientModel.objects.create(business=cls.other_business, unit=other_unit, name="Salt", sku="SALT")
        category = MenuCategory.objects.create(branch=cls.branch, name="Main")
        cls.burger = MenuItem.objects.create(category=category, name="Burger", sku="BURGER", preparation_time=10)
        cls.regular = MenuItemVariant.objects.create(food_item=cls.burger, name="Regular", sku="BURGER-R", base_price="100.00", is_default=True)
        cls.double = MenuItemVariant.objects.create(food_item=cls.burger, name="Double", sku="BURGER-D", base_price="150.00")
        cls.combo = ComboMeal.objects.create(branch=cls.branch, name="Burger Combo", combo_price="180.00")
        ComboItem.objects.create(combo=cls.combo, menu_item=cls.burger, variant=cls.regular, quantity=2)

    def setUp(self):
        self.client.force_authenticate(self.owner)
        RecipeIngredientModel.objects.create(business=self.business, menu_item=self.burger, ingredient=self.bun, quantity="1.000")
        RecipeIngredientModel.objects.create(business=self.business, menu_item=self.burger, variant=self.double, ingredient=self.patty, quantity="2.000")
        self.set_stock(self.bun, "10.000")
        self.set_stock(self.patty, "10.000")

    def set_stock(self, ingredient, quantity):
        IngredientStockModel.objects.update_or_create(
            branch=self.branch, warehouse=self.warehouse, ingredient=ingredient,
            defaults={"quantity": quantity, "avg_cost": "4.00", "last_purchase_price": "4.00"},
        )

    def stock(self, ingredient):
        return IngredientStockModel.objects.get(branch=self.branch, warehouse=self.warehouse, ingredient=ingredient).quantity

    def order_payload(self, items):
        return {"branch_id": str(self.branch.pk), "order_type": OrderModel.OrderType.TAKEAWAY, "items": items}

    def burger_item(self, variant, quantity):
        return {"menu_item_id": str(self.burger.pk), "variant_id": str(variant.pk), "quantity": quantity}

    def test_recipe_crud_and_validation(self):
        payload = {"menu_item_id": str(self.burger.pk), "variant_id": str(self.regular.pk), "ingredient_id": str(self.patty.pk), "quantity": "1.000"}
        response = self.client.post("/api/recipe-ingredients/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data["data"]
        self.assertEqual(data["variant_name"], "Regular")
        self.assertEqual(data["ingredient"]["name"], "Patty")
        self.assertEqual(self.client.post("/api/recipe-ingredients/", payload, format="json").status_code, 400)
        self.assertEqual(self.client.get(f"/api/recipe-ingredients/?menu_item_id={self.burger.pk}").data["count"], 3)
        self.assertEqual(self.client.patch(f"/api/recipe-ingredients/{data['id']}/", {"quantity": "0"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/recipe-ingredients/{data['id']}/", {"quantity": "1.500"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/recipe-ingredients/{data['id']}/").status_code, 200)

        other_item = MenuItem.objects.create(category=self.burger.category, name="Fries", sku="FRIES", preparation_time=5)
        bad_variant = dict(payload, menu_item_id=str(other_item.pk))
        self.assertIn("variant_id", self.client.post("/api/recipe-ingredients/", bad_variant, format="json").data)
        foreign = dict(payload, ingredient_id=str(self.other_ingredient.pk))
        self.assertIn("ingredient_id", self.client.post("/api/recipe-ingredients/", foreign, format="json").data)

        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/recipe-ingredients/").data["count"], 0)

    def test_order_deducts_shared_and_variant_ingredients(self):
        response = self.client.post("/api/orders/", self.order_payload([self.burger_item(self.double, 2), self.burger_item(self.regular, 1)]), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(self.stock(self.bun), Decimal("7.000"))
        self.assertEqual(self.stock(self.patty), Decimal("6.000"))
        movements = StockMovementModel.objects.filter(reference_id=response.data["data"]["id"])
        self.assertEqual(set(movements.values_list("movement_type", flat=True)), {StockMovementModel.MovementType.SALE})

    def test_insufficient_stock_blocks_order(self):
        self.set_stock(self.patty, "1.000")
        response = self.client.post("/api/orders/", self.order_payload([self.burger_item(self.double, 1)]), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Patty", str(response.data["items"]))
        self.assertFalse(OrderModel.objects.exists())
        self.assertEqual(self.stock(self.bun), Decimal("10.000"))

    def test_missing_sale_warehouse_blocks_recipe_orders_only(self):
        self.warehouse.is_default_sale_warehouse = False
        self.warehouse.save()
        self.assertEqual(self.client.post("/api/orders/", self.order_payload([self.burger_item(self.regular, 1)]), format="json").status_code, 400)
        RecipeIngredientModel.objects.all().delete()
        self.assertEqual(self.client.post("/api/orders/", self.order_payload([self.burger_item(self.regular, 1)]), format="json").status_code, 201)

    def test_order_edit_cancel_and_delete_return_stock(self):
        response = self.client.post("/api/orders/", self.order_payload([self.burger_item(self.double, 3)]), format="json")
        order_id = response.data["data"]["id"]
        self.assertEqual((self.stock(self.bun), self.stock(self.patty)), (Decimal("7.000"), Decimal("4.000")))

        update = self.client.patch(f"/api/orders/{order_id}/", {"items": [self.burger_item(self.double, 1)]}, format="json")
        self.assertEqual(update.status_code, 200, update.data)
        self.assertEqual((self.stock(self.bun), self.stock(self.patty)), (Decimal("9.000"), Decimal("8.000")))

        ticket_item = KitchenTicketItemModel.objects.get(ticket__order_id=order_id)
        self.assertEqual(self.client.post(f"/api/kitchen-ticket-items/{ticket_item.pk}/cancel/", {}, format="json").status_code, 200)
        self.assertEqual((self.stock(self.bun), self.stock(self.patty)), (Decimal("10.000"), Decimal("10.000")))

        self.client.patch(f"/api/orders/{order_id}/", {"items": [self.burger_item(self.regular, 2)]}, format="json")
        self.assertEqual(self.stock(self.bun), Decimal("8.000"))
        self.assertEqual(self.client.delete(f"/api/orders/{order_id}/").status_code, 200)
        self.assertEqual((self.stock(self.bun), self.stock(self.patty)), (Decimal("10.000"), Decimal("10.000")))
        returns = StockMovementModel.objects.filter(movement_type=StockMovementModel.MovementType.SALE_RETURN)
        self.assertTrue(returns.exists())
        self.assertEqual(IngredientStockModel.objects.get(ingredient=self.bun).last_purchase_price, Decimal("4.00"))

    def test_combo_uses_component_recipes(self):
        response = self.client.post("/api/orders/", self.order_payload([{"combo_id": str(self.combo.pk), "quantity": 2}]), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(self.stock(self.bun), Decimal("6.000"))
        self.assertEqual(self.stock(self.patty), Decimal("10.000"))
