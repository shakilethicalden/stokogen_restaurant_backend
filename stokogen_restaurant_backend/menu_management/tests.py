from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from menu_management.models import ComboMeal, MenuCategory, MenuItem
from users_auth.models import BusinessModel, PlanModel, User


class MenuManagementAPITests(APITestCase):
    def setUp(self):
        self.super_admin = User.objects.create_user(
            username="super@example.com",
            email="super@example.com",
            password="StrongPass123",
            role=User.Role.SUPER_ADMIN,
        )
        self.business_admin = User.objects.create_user(
            username="owner@example.com",
            email="owner@example.com",
            password="StrongPass123",
            role=User.Role.BUSINESS_ADMIN,
        )
        self.other_business_admin = User.objects.create_user(
            username="other@example.com",
            email="other@example.com",
            password="StrongPass123",
            role=User.Role.BUSINESS_ADMIN,
        )
        self.plan = PlanModel.objects.create(
            name=PlanModel.PlanType.STARTER,
            billing_cycle=PlanModel.BillingCycle.MONTHLY,
            description="Starter plan",
            price="29.99",
            plan_order_id=10,
        )
        self.business = BusinessModel.objects.create(
            owner=self.business_admin,
            name="Owner Restaurant Menu",
            contact_person="Owner",
            address="Owner Address",
            phone_number="01811111111",
            email="owner-menu@example.com",
            plan=self.plan,
        )
        self.other_business = BusinessModel.objects.create(
            owner=self.other_business_admin,
            name="Other Restaurant Menu",
            contact_person="Other",
            address="Other Address",
            phone_number="01822222222",
            email="other-menu@example.com",
            plan=self.plan,
        )
        self.branch = BranchModel.objects.create(business=self.business, name="Main Menu Branch")
        self.other_branch = BranchModel.objects.create(business=self.other_business, name="Other Menu Branch")

    def create_category(self):
        return MenuCategory.objects.create(
            branch=self.branch,
            name="Pizza",
            description="Pizza items",
        )

    def create_item(self):
        category = self.create_category()
        return MenuItem.objects.create(
            category=category,
            name="Margherita",
            description="Classic",
            preparation_time=15,
            sku="PIZ-MAR",
        )

    def test_business_admin_can_create_complete_menu_chain(self):
        self.client.force_authenticate(user=self.business_admin)

        category_response = self.client.post(
            "/api/menu-categories/",
            {
                "branch_id": str(self.branch.id),
                "name": "Pizza",
                "description": "Pizza items",
                "sort_order": 1,
            },
            format="json",
        )
        self.assertEqual(category_response.status_code, status.HTTP_201_CREATED)
        category_id = category_response.data["data"]["id"]
        self.assertEqual(category_response.data["data"]["slug"], "pizza")

        item_response = self.client.post(
            "/api/menu-items/",
            {
                "category_id": category_id,
                "name": "Margherita",
                "description": "Classic",
                "preparation_time": 15,
                "sku": "PIZ-MAR",
            },
            format="json",
        )
        self.assertEqual(item_response.status_code, status.HTTP_201_CREATED)
        item_id = item_response.data["data"]["id"]
        self.assertEqual(item_response.data["data"]["slug"], "margherita")

        variant_response = self.client.post(
            "/api/menu-item-variants/",
            {
                "food_item_id": item_id,
                "name": "Regular",
                "sku": "PIZ-MAR-REG",
                "base_price": "12.00",
                "discount_price": "10.00",
                "is_default": True,
            },
            format="json",
        )
        self.assertEqual(variant_response.status_code, status.HTTP_201_CREATED)
        variant_id = variant_response.data["data"]["id"]
        self.assertEqual(variant_response.data["data"]["final_price"], "10.00")
        self.assertNotIn("cost_price", variant_response.data["data"])

        addon_response = self.client.post(
            "/api/menu-item-addons/",
            {"food_item_id": item_id, "name": "Extra Cheese", "price": "2.00"},
            format="json",
        )
        self.assertEqual(addon_response.status_code, status.HTTP_201_CREATED)

        group_response = self.client.post(
            "/api/modifier-groups/",
            {"food_item_id": item_id, "name": "Crust", "min_select": 1, "max_select": 1},
            format="json",
        )
        self.assertEqual(group_response.status_code, status.HTTP_201_CREATED)
        group_id = group_response.data["data"]["id"]

        option_response = self.client.post(
            "/api/modifier-options/",
            {"group_id": group_id, "name": "Thin", "extra_price": "0.00", "is_default": True},
            format="json",
        )
        self.assertEqual(option_response.status_code, status.HTTP_201_CREATED)

        combo_response = self.client.post(
            "/api/combo-meals/",
            {
                "branch_id": str(self.branch.id),
                "name": "Pizza Combo",
                "combo_price": "15.00",
            },
            format="json",
        )
        self.assertEqual(combo_response.status_code, status.HTTP_201_CREATED)
        combo_id = combo_response.data["data"]["id"]
        self.assertEqual(combo_response.data["data"]["slug"], "pizza-combo")

        combo_item_response = self.client.post(
            "/api/combo-items/",
            {"combo_id": combo_id, "menu_item_id": item_id, "variant_id": variant_id, "quantity": 1},
            format="json",
        )
        self.assertEqual(combo_item_response.status_code, status.HTTP_201_CREATED)

        now = timezone.now()
        offer_response = self.client.post(
            "/api/offers/",
            {
                "branch_id": str(self.branch.id),
                "title": "Launch Offer",
                "code": "LAUNCH10",
                "discount_type": "percent",
                "discount_value": "10.00",
                "applies_to_item_ids": [item_id],
                "applies_to_category_ids": [category_id],
                "start_at": now.isoformat(),
                "end_at": (now + timedelta(days=7)).isoformat(),
            },
            format="json",
        )
        self.assertEqual(offer_response.status_code, status.HTTP_201_CREATED)

    def test_super_admin_cannot_create_menu_resource(self):
        self.client.force_authenticate(user=self.super_admin)
        response = self.client.post(
            "/api/menu-categories/",
            {"branch_id": str(self.branch.id), "name": "Blocked"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_business_admin_cannot_use_other_business_branch(self):
        self.client.force_authenticate(user=self.business_admin)
        response = self.client.post(
            "/api/menu-categories/",
            {"branch_id": str(self.other_branch.id), "name": "Other"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_business_admin_only_sees_own_menu(self):
        self.create_category()
        MenuCategory.objects.create(branch=self.other_branch, name="Other")

        self.client.force_authenticate(user=self.business_admin)
        owner_response = self.client.get("/api/menu-categories/")
        self.assertEqual(owner_response.status_code, status.HTTP_200_OK)
        self.assertEqual(owner_response.data["count"], 1)

        self.client.force_authenticate(user=self.super_admin)
        super_response = self.client.get("/api/menu-categories/")
        self.assertEqual(super_response.status_code, status.HTTP_200_OK)
        self.assertEqual(super_response.data["count"], 2)

    def test_soft_delete_hides_menu_item(self):
        item = self.create_item()
        self.client.force_authenticate(user=self.business_admin)

        delete_response = self.client.delete(f"/api/menu-items/{item.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_200_OK)

        list_response = self.client.get("/api/menu-items/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["count"], 0)
