from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from menu_management.models import ComboMeal, MenuCategory, MenuItem, MenuItemVariant, ModifierGroup, ModifierOption
from order_management.models import OrderModel
from users_auth.models import BusinessModel, User


class OrderModifierAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        category = MenuCategory.objects.create(branch=cls.branch, name="Mains")
        cls.burger = MenuItem.objects.create(category=category, name="Burger", sku="BURGER", preparation_time=10)
        MenuItemVariant.objects.create(food_item=cls.burger, name="Regular", sku="B-R", base_price="100.00", is_default=True)
        cls.spice = ModifierGroup.objects.create(food_item=cls.burger, name="Spice", is_required=True, min_select=1, max_select=1)
        cls.mild = ModifierOption.objects.create(group=cls.spice, name="Mild", is_default=True)
        cls.hot = ModifierOption.objects.create(group=cls.spice, name="Hot", extra_price="5.00")
        cls.extras = ModifierGroup.objects.create(food_item=cls.burger, name="Extras", min_select=0, max_select=2)
        cls.cheese = ModifierOption.objects.create(group=cls.extras, name="Cheese", extra_price="10.00")
        cls.bacon = ModifierOption.objects.create(group=cls.extras, name="Bacon", extra_price="20.00")
        cls.egg = ModifierOption.objects.create(group=cls.extras, name="Egg", extra_price="15.00")
        fries = MenuItem.objects.create(category=category, name="Fries", sku="FRIES", preparation_time=5)
        size = ModifierGroup.objects.create(food_item=fries, name="Size")
        cls.large = ModifierOption.objects.create(group=size, name="Large", extra_price="30.00")
        cls.combo = ComboMeal.objects.create(branch=cls.branch, name="Combo", combo_price="150.00")

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def order(self, *options, quantity=1, **item_overrides):
        item = {"menu_item_id": str(self.burger.pk), "quantity": quantity,
                "modifiers": [{"modifier_option_id": str(option.pk)} for option in options]}
        item.update(item_overrides)
        payload = {"branch_id": str(self.branch.pk), "order_type": OrderModel.OrderType.TAKEAWAY, "items": [item]}
        return self.client.post("/api/orders/", payload, format="json")

    def test_modifiers_are_priced_and_snapshotted(self):
        response = self.order(self.hot, self.cheese, self.bacon, quantity=2)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        item = response.data["data"]["items"][0]
        self.assertEqual(item["total_price"], "270.00")
        self.assertEqual(
            [(m["group_name"], m["name"], m["extra_price"]) for m in item["modifiers"]],
            [("Spice", "Hot", "5.00"), ("Extras", "Cheese", "10.00"), ("Extras", "Bacon", "20.00")],
        )
        self.hot.extra_price = "50.00"
        self.hot.save()
        detail = self.client.get(f"/api/orders/{response.data['data']['id']}/")
        self.assertEqual(detail.data["data"]["items"][0]["modifiers"][0]["extra_price"], "5.00")

        ticket = self.client.get("/api/kitchen-tickets/").data["data"][0]
        self.assertEqual([m["name"] for m in ticket["items"][0]["modifiers"]], ["Hot", "Cheese", "Bacon"])

    def test_required_group_uses_default_option(self):
        response = self.order()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        item = response.data["data"]["items"][0]
        self.assertEqual([m["name"] for m in item["modifiers"]], ["Mild"])
        self.assertEqual(item["total_price"], "100.00")

    def test_required_group_without_default_is_rejected(self):
        self.mild.is_default = False
        self.mild.save()
        response = self.order(self.cheese)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Spice", str(response.data["modifiers"]))

    def test_invalid_selections_are_rejected(self):
        self.assertIn("at most 2", str(self.order(self.cheese, self.bacon, self.egg).data))
        self.assertIn("at most 1", str(self.order(self.mild, self.hot).data))
        self.assertIn("modifier_option_id", self.order(self.large).data)
        self.assertIn("modifier_option_id", self.order(self.cheese, self.cheese).data)
        self.bacon.is_available = False
        self.bacon.save()
        self.assertIn("not available", str(self.order(self.bacon).data))
        combo = self.order(self.cheese, menu_item_id=None, combo_id=str(self.combo.pk))
        self.assertIn("modifier_option_id", combo.data)
        self.assertFalse(OrderModel.objects.exists())

    def test_update_replaces_modifiers(self):
        order_id = self.order(self.hot, self.cheese).data["data"]["id"]
        item = {"menu_item_id": str(self.burger.pk), "quantity": 1, "modifiers": [{"modifier_option_id": str(self.egg.pk)}]}
        response = self.client.patch(f"/api/orders/{order_id}/", {"items": [item]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        data = response.data["data"]
        self.assertEqual([m["name"] for m in data["items"][0]["modifiers"]], ["Mild", "Egg"])
        self.assertEqual(data["subtotal"], "115.00")
