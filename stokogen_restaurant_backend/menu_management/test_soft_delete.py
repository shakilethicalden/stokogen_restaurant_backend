from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from menu_management.models import (
    ComboItem,
    ComboMeal,
    MenuCategory,
    MenuItem,
    MenuItemAddon,
    MenuItemVariant,
    ModifierGroup,
    ModifierOption,
)
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


class MenuAvailabilityAndSoftDeleteTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.cashier = User.objects.create_user(username="cashier@example.com", email="cashier@example.com", role=User.Role.CASHIER)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.other_branch = BranchModel.objects.create(name="Other Main", business=cls.other_business)
        StaffModel.objects.create(user=cls.cashier, business=cls.business, branch=cls.branch, full_name="Cashier",
                                  email="cashier@example.com", join_date="2026-01-01", role="CASHIER")

    def setUp(self):
        self.client.force_authenticate(self.owner)
        self.category = MenuCategory.objects.create(branch=self.branch, name="Mains")
        self.burger = MenuItem.objects.create(category=self.category, name="Burger", sku="BURGER", preparation_time=10)
        self.regular = MenuItemVariant.objects.create(food_item=self.burger, name="Regular", sku="B-REG", base_price="100.00", is_default=True)
        self.large = MenuItemVariant.objects.create(food_item=self.burger, name="Large", sku="B-LRG", base_price="150.00")
        self.cheese = MenuItemAddon.objects.create(food_item=self.burger, name="Cheese", price="10.00")
        self.spice = ModifierGroup.objects.create(food_item=self.burger, name="Spice", max_select=1)
        self.hot = ModifierOption.objects.create(group=self.spice, name="Hot")
        self.mild = ModifierOption.objects.create(group=self.spice, name="Mild")
        self.combo = ComboMeal.objects.create(branch=self.branch, name="Burger Combo", combo_price="120.00")
        ComboItem.objects.create(combo=self.combo, menu_item=self.burger, variant=self.regular)

    def order(self, *items):
        payload = {"branch_id": str(self.branch.pk), "order_type": "TAKEAWAY", "items": list(items)}
        return self.client.post("/api/orders/", payload, format="json")

    def burger_line(self, variant=None, **extra):
        return {"menu_item_id": str(self.burger.pk), "variant_id": str((variant or self.regular).pk), "quantity": 1, **extra}

    def assert_blocked(self, response, text, field="items"):
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn(text, str(response.data[field]))

    def update(self, obj, **fields):
        type(obj).objects.filter(pk=obj.pk).update(**fields)

    def test_unavailable_menu_items_cannot_be_ordered(self):
        self.assertEqual(self.order(self.burger_line()).status_code, status.HTTP_201_CREATED)
        self.update(self.burger, is_available=False)
        self.assert_blocked(self.order(self.burger_line()), "Burger is not available right now.")
        self.update(self.burger, is_available=True, is_active=False)
        self.assert_blocked(self.order(self.burger_line()), "Burger is not on the menu.")
        self.update(self.burger, is_active=True)
        self.update(self.category, is_active=False)
        self.assert_blocked(self.order(self.burger_line()), "not on the menu")
        self.update(self.category, is_active=True)

        self.update(self.large, is_available=False)
        self.assert_blocked(self.order(self.burger_line(self.large)), "Burger - Large is not available")
        self.client.delete(f"/api/menu-item-variants/{self.large.pk}/")
        self.assert_blocked(self.order(self.burger_line(self.large)), "Burger - Large has been removed")
        self.update(self.cheese, is_available=False)
        self.assert_blocked(self.order(self.burger_line(addons=[{"addon_id": str(self.cheese.pk)}])), "Cheese", "addon_id")
        self.client.delete(f"/api/modifier-options/{self.hot.pk}/")
        self.assert_blocked(self.order(self.burger_line(modifiers=[{"modifier_option_id": str(self.hot.pk)}])), "Hot", "modifier_option_id")

        self.client.delete(f"/api/menu-items/{self.burger.pk}/")
        self.assert_blocked(self.order(self.burger_line()), "Burger has been removed from the menu.")

    def test_time_windows_use_branch_time(self):
        now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        self.update(self.burger, available_from=(now + timedelta(hours=1)).time(), available_to=(now + timedelta(hours=2)).time())
        self.assert_blocked(self.order(self.burger_line()), "Burger is not served at this time.")
        # A window around now; near midnight this becomes an overnight window like 23:30-01:30.
        self.update(self.burger, available_from=(now - timedelta(hours=1)).time(), available_to=(now + timedelta(hours=1)).time())
        self.assertEqual(self.order(self.burger_line()).status_code, status.HTTP_201_CREATED)
        self.update(self.category, available_from=(now + timedelta(hours=3)).time(), available_to=(now + timedelta(hours=4)).time())
        self.assert_blocked(self.order(self.burger_line()), "not served at this time")

    def test_combo_rules(self):
        combo_line = {"combo_id": str(self.combo.pk), "quantity": 1}
        self.assertEqual(self.order(combo_line).status_code, status.HTTP_201_CREATED)
        self.update(self.combo, valid_to=timezone.now() - timedelta(days=1))
        self.assert_blocked(self.order(combo_line), "Burger Combo is not offered at this time.")
        self.update(self.combo, valid_to=None, is_active=False)
        self.assert_blocked(self.order(combo_line), "Burger Combo is not available right now.")
        self.update(self.combo, is_active=True)
        self.update(self.burger, is_available=False)
        self.assert_blocked(self.order(combo_line), "Burger Combo is not available: Burger is not available right now.")

    def test_editing_order_keeps_items_already_ordered(self):
        line = self.burger_line(self.large, addons=[{"addon_id": str(self.cheese.pk)}], modifiers=[{"modifier_option_id": str(self.hot.pk)}])
        order = self.order(line).data["data"]
        self.update(self.large, is_available=False)
        self.update(self.cheese, is_available=False)
        self.update(self.hot, is_deleted=True)
        self.update(self.spice, is_deleted=True)
        kept = self.client.patch(f"/api/orders/{order['id']}/", {"items": [{**line, "quantity": 2}]}, format="json")
        self.assertEqual(kept.status_code, status.HTTP_200_OK, kept.data)
        self.assertEqual([m["name"] for m in kept.data["data"]["items"][0]["modifiers"]], ["Hot"])
        fries = MenuItem.objects.create(category=self.category, name="Fries", sku="FRIES", preparation_time=5, is_available=False)
        MenuItemVariant.objects.create(food_item=fries, name="Small", sku="F-S", base_price="50.00", is_default=True)
        new_line = {"menu_item_id": str(fries.pk), "quantity": 1}
        self.assert_blocked(self.client.patch(f"/api/orders/{order['id']}/", {"items": [line, new_line]}, format="json"), "Fries")

    def test_nested_lists_hide_deleted_records(self):
        self.client.delete(f"/api/menu-item-variants/{self.large.pk}/")
        self.client.delete(f"/api/modifier-options/{self.hot.pk}/")
        self.client.delete(f"/api/menu-item-addons/{self.cheese.pk}/")
        item = self.client.get(f"/api/menu-items/{self.burger.pk}/").data["data"]
        self.assertEqual([v["name"] for v in item["variants"]], ["Regular"])
        self.assertEqual(item["addons"], [])
        self.assertEqual([o["name"] for o in item["modifier_groups"][0]["options"]], ["Mild"])
        combo_item = ComboItem.objects.get()
        self.client.delete(f"/api/combo-items/{combo_item.pk}/")
        self.assertEqual(self.client.get(f"/api/combo-meals/{self.combo.pk}/").data["data"]["items"], [])

    def test_names_and_skus_can_be_reused_after_delete(self):
        variant = {"food_item_id": str(self.burger.pk), "name": "Large", "sku": "B-LRG", "base_price": "160.00"}
        self.assertIn("name", self.client.post("/api/menu-item-variants/", variant, format="json").data)
        self.assertIn("sku", self.client.post("/api/menu-item-variants/", {**variant, "name": "XL", "sku": "b-lrg"}, format="json").data)
        self.client.delete(f"/api/menu-item-variants/{self.large.pk}/")
        self.assertEqual(self.client.post("/api/menu-item-variants/", variant, format="json").status_code, status.HTTP_201_CREATED)

        item = {"category_id": str(self.category.pk), "name": "New Burger", "sku": "burger", "preparation_time": 5}
        self.assertIn("sku", self.client.post("/api/menu-items/", item, format="json").data)
        self.client.delete(f"/api/menu-items/{self.burger.pk}/")
        self.assertEqual(self.client.post("/api/menu-items/", item, format="json").status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(self.other_owner)
        other_category = MenuCategory.objects.create(branch=self.other_branch, name="Mains")
        other_item = {**item, "category_id": str(other_category.pk)}
        self.assertEqual(self.client.post("/api/menu-items/", other_item, format="json").status_code, status.HTTP_201_CREATED)

    def test_offer_codes_are_unique_per_business(self):
        offer = {"branch_id": str(self.branch.pk), "title": "Ten", "code": "TEN", "discount_type": "percent", "discount_value": "10",
                 "start_at": timezone.now().isoformat(), "end_at": (timezone.now() + timedelta(days=1)).isoformat()}
        first = self.client.post("/api/offers/", offer, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertIn("code", self.client.post("/api/offers/", {**offer, "code": "ten"}, format="json").data)
        self.client.delete(f"/api/offers/{first.data['data']['id']}/")
        self.assertEqual(self.client.post("/api/offers/", offer, format="json").status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(self.other_owner)
        other = {**offer, "branch_id": str(self.other_branch.pk)}
        self.assertEqual(self.client.post("/api/offers/", other, format="json").status_code, status.HTTP_201_CREATED)

    def test_trash_and_restore(self):
        self.client.delete(f"/api/menu-items/{self.burger.pk}/")
        self.assertEqual(self.client.get("/api/menu-items/").data["count"], 0)
        trash = self.client.get("/api/menu-items/?deleted=true").data
        self.assertEqual([row["name"] for row in trash["data"]], ["Burger"])

        replacement = {"category_id": str(self.category.pk), "name": "Burger 2", "sku": "BURGER", "preparation_time": 5}
        new_id = self.client.post("/api/menu-items/", replacement, format="json").data["data"]["id"]
        self.assertIn("sku", self.client.post(f"/api/menu-items/{self.burger.pk}/restore/").data)
        self.client.delete(f"/api/menu-items/{new_id}/")
        restored = self.client.post(f"/api/menu-items/{self.burger.pk}/restore/")
        self.assertEqual(restored.status_code, status.HTTP_200_OK, restored.data)
        self.assertEqual([v["name"] for v in restored.data["data"]["variants"]], ["Regular", "Large"])
        self.assertEqual(self.client.get("/api/menu-items/").data["count"], 1)
        self.assertEqual(self.client.post(f"/api/menu-items/{self.burger.pk}/restore/").status_code, status.HTTP_404_NOT_FOUND)

        self.client.delete(f"/api/menu-items/{self.burger.pk}/")
        self.client.delete(f"/api/menu-categories/{self.category.pk}/")
        self.assertIn("category", self.client.post(f"/api/menu-items/{self.burger.pk}/restore/").data)
        self.assertEqual(self.client.post(f"/api/menu-categories/{self.category.pk}/restore/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(f"/api/menu-items/{self.burger.pk}/restore/").status_code, status.HTTP_200_OK)
        # A deleted category hides its items; restoring the category shows them again.
        self.client.delete(f"/api/menu-categories/{self.category.pk}/")
        self.assertEqual(self.client.get("/api/menu-items/").data["count"], 0)
        self.client.post(f"/api/menu-categories/{self.category.pk}/restore/")
        self.assertEqual(self.client.get("/api/menu-items/").data["count"], 1)

        self.client.delete(f"/api/combo-meals/{self.combo.pk}/")
        self.assertEqual(self.client.post(f"/api/combo-meals/{self.combo.pk}/restore/").status_code, status.HTTP_200_OK)

    def test_staff_can_read_menu_but_not_change_or_restore(self):
        self.client.delete(f"/api/menu-items/{self.burger.pk}/")
        MenuItem.objects.create(category=self.category, name="Fries", sku="FRIES", preparation_time=5)
        self.client.force_authenticate(self.cashier)
        menu = self.client.get("/api/menu-items/")
        self.assertEqual([row["name"] for row in menu.data["data"]], ["Fries"])
        self.assertEqual([row["name"] for row in self.client.get("/api/menu-items/?deleted=true").data["data"]], ["Fries"])
        self.assertEqual(self.client.get("/api/menu-categories/").data["count"], 1)
        self.assertEqual(self.client.post(f"/api/menu-items/{self.burger.pk}/restore/").status_code, status.HTTP_403_FORBIDDEN)
        item = {"category_id": str(self.category.pk), "name": "Tea", "sku": "TEA", "preparation_time": 1}
        self.assertEqual(self.client.post("/api/menu-items/", item, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get("/api/menu-items/").data["count"], 0)
