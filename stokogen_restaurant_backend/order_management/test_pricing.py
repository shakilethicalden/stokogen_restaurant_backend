from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant, Offer
from order_management.models import OrderModel, PaymentModel
from users_auth.models import BusinessModel, User


class OrderPricingAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business, vat_tax_percentage="5.00")
        cls.no_vat_branch = BranchModel.objects.create(name="No VAT", business=cls.business)
        cls.mains = MenuCategory.objects.create(branch=cls.branch, name="Mains")
        cls.drinks = MenuCategory.objects.create(branch=cls.branch, name="Drinks")
        cls.burger = MenuItem.objects.create(category=cls.mains, name="Burger", sku="BURGER", preparation_time=10)
        cls.burger_regular = MenuItemVariant.objects.create(food_item=cls.burger, name="Regular", sku="B-R", base_price="100.00", is_default=True)
        cls.cola = MenuItem.objects.create(category=cls.drinks, name="Cola", sku="COLA", preparation_time=1)
        cls.cola_regular = MenuItemVariant.objects.create(food_item=cls.cola, name="Can", sku="C-R", base_price="50.00", is_default=True)
        other_category = MenuCategory.objects.create(branch=cls.no_vat_branch, name="Mains")
        cls.other_item = MenuItem.objects.create(category=other_category, name="Pizza", sku="PIZZA", preparation_time=10)
        MenuItemVariant.objects.create(food_item=cls.other_item, name="Small", sku="P-S", base_price="80.00", is_default=True)

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def make_offer(self, **overrides):
        now = timezone.now()
        data = {
            "branch": self.branch, "title": "Ten Percent", "code": "TEN", "discount_type": "percent",
            "discount_value": "10.00", "start_at": now - timedelta(days=1), "end_at": now + timedelta(days=1),
        }
        data.update(overrides)
        return Offer.objects.create(**data)

    def payload(self, burgers=2, colas=0, branch=None, **overrides):
        items = [{"menu_item_id": str(self.burger.pk), "quantity": burgers}]
        if colas:
            items.append({"menu_item_id": str(self.cola.pk), "quantity": colas})
        data = {"branch_id": str((branch or self.branch).pk), "order_type": OrderModel.OrderType.TAKEAWAY, "items": items}
        data.update(overrides)
        return data

    def create(self, **kwargs):
        return self.client.post("/api/orders/", self.payload(**kwargs), format="json")

    def test_branch_vat_is_calculated_after_manual_discount(self):
        response = self.create(discount_amount="20.00", tax_amount="99.00")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data["data"]
        self.assertEqual((data["subtotal"], data["discount_amount"], data["tax_amount"]), ("200.00", "20.00", "9.00"))
        self.assertEqual(data["payable_amount"], "189.00")

    def test_manual_tax_is_kept_when_branch_has_no_vat(self):
        payload = self.payload(branch=self.no_vat_branch, tax_amount="7.00")
        payload["items"] = [{"menu_item_id": str(self.other_item.pk), "quantity": 1}]
        response = self.client.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["data"]["tax_amount"], "7.00")

    def test_percent_offer_by_code_with_cap(self):
        self.make_offer(max_discount="25.00")
        response = self.create(burgers=3, offer_code="ten")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.data["data"]
        self.assertEqual(data["offer"]["code"], "TEN")
        self.assertEqual((data["discount_amount"], data["tax_amount"], data["payable_amount"]), ("25.00", "13.75", "288.75"))

    def test_item_restricted_offer_only_discounts_matching_items(self):
        offer = self.make_offer(code=None, discount_value="20.00")
        offer.applies_to_categories.add(self.drinks)
        response = self.create(burgers=1, colas=2, offer_id=str(offer.pk))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["data"]["discount_amount"], "20.00")
        no_match = self.create(burgers=1, offer_id=str(offer.pk))
        self.assertIn("offer_id", no_match.data)

    def test_invalid_offers_are_rejected(self):
        now = timezone.now()
        expired = self.make_offer(code="OLD", end_at=now - timedelta(hours=1))
        inactive = self.make_offer(code="OFF", is_active=False)
        other_branch = self.make_offer(code="ELSE", branch=self.no_vat_branch)
        minimum = self.make_offer(code="MIN", discount_type="flat", discount_value="30.00", min_order_amount="500.00")
        for offer in (expired, inactive, other_branch, minimum):
            response = self.create(offer_id=str(offer.pk))
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, offer.code)
            self.assertIn("offer_id", response.data)
        self.assertIn("offer_code", self.create(offer_code="NOPE").data)
        self.make_offer()
        self.assertIn("discount_amount", self.create(offer_code="TEN", discount_amount="5.00").data)
        self.assertIn("discount_amount", self.create(discount_amount="500.00").data)
        self.assertFalse(OrderModel.objects.exists())

    def test_update_recalculates_and_removing_offer_clears_discount(self):
        self.make_offer()
        order_id = self.create(burgers=2, offer_code="TEN").data["data"]["id"]
        updated = self.client.patch(f"/api/orders/{order_id}/", {"items": [{"menu_item_id": str(self.burger.pk), "quantity": 4}]}, format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual((updated.data["data"]["discount_amount"], updated.data["data"]["tax_amount"]), ("40.00", "18.00"))
        cleared = self.client.patch(f"/api/orders/{order_id}/", {"offer_id": None}, format="json")
        self.assertEqual(cleared.status_code, 200, cleared.data)
        self.assertEqual((cleared.data["data"]["offer"], cleared.data["data"]["discount_amount"], cleared.data["data"]["tax_amount"]), (None, "0.00", "20.00"))

    def test_recalculation_cannot_drop_payable_below_completed_payments(self):
        self.make_offer()
        order_id = self.create(burgers=2).data["data"]["id"]
        PaymentModel.objects.create(order_id=order_id, amount="210.00", payment_method=PaymentModel.Method.CASH)
        response = self.client.patch(f"/api/orders/{order_id}/", {"offer_code": "TEN"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIsNone(OrderModel.objects.get(pk=order_id).offer_id)
