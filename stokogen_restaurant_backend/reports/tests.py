from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel, WarehouseModel
from inventory_purchasing_management.models import (
    IngredientModel,
    IngredientStockModel,
    PurchaseOrderModel,
    StockMovementModel,
    SupplierModel,
    UnitModel,
)
from order_management.models import OrderItemModel, OrderModel, PaymentModel, ReservationModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


def make_user(email, role):
    return User.objects.create_user(username=email, email=email, role=role)


class ReportAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("owner@example.com", User.Role.BUSINESS_ADMIN)
        cls.other_owner = make_user("other@example.com", User.Role.BUSINESS_ADMIN)
        cls.super_admin = make_user("super@example.com", User.Role.SUPER_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other")
        cls.main = BranchModel.objects.create(name="Main", business=cls.business)
        cls.second = BranchModel.objects.create(name="Second", business=cls.business)
        cls.manager = cls.staff_user("manager@example.com", User.Role.MANAGER, cls.main)
        cls.waiter = cls.staff_user("waiter@example.com", User.Role.WAITER, cls.main)
        cls.storekeeper = cls.staff_user("store@example.com", User.Role.INVENTORY_MANAGER, cls.main)

        now = timezone.now()
        cls.o1 = cls.order(cls.main, "ORD-1", "200.00", discount="20.00", tax="9.00", paid="189.00", status="PAID")
        cls.o2 = cls.order(cls.main, "ORD-2", "100.00", order_type="TAKEAWAY")
        cls.o3 = cls.order(cls.second, "ORD-3", "50.00", paid="50.00", status="PAID")
        cls.o4 = cls.order(cls.main, "ORD-4", "80.00", created_at=now - timedelta(days=1))
        cls.order(cls.main, "ORD-OLD", "40.00", created_at=now - timedelta(days=40))
        cls.item(cls.o1, "Burger - Regular", 2, "200.00")
        cls.item(cls.o2, "Tea", 5, "100.00")
        cls.item(cls.o2, "Cake", 9, "90.00", kitchen_status="CANCELLED")
        cls.item(cls.o3, "Burger - Regular", 1, "50.00")
        PaymentModel.objects.create(order=cls.o1, amount="189.00", payment_method="CASH", status="COMPLETED")
        PaymentModel.objects.create(order=cls.o3, amount="50.00", payment_method="CARD", status="COMPLETED")
        PaymentModel.objects.create(order=cls.o2, amount="30.00", payment_method="CARD", status="PENDING")
        PaymentModel.objects.create(order=cls.o2, amount="10.00", payment_method="MOBILE_BANKING", status="REFUNDED")

        cls.t1 = TableModel.objects.create(branch=cls.main, table_number="T1", capacity=4, status="OCCUPIED")
        cls.t2 = TableModel.objects.create(branch=cls.main, table_number="T2", capacity=4)
        TableModel.objects.create(branch=cls.main, table_number="T3", capacity=4)
        soon = timezone.localtime() + timedelta(minutes=10)
        reservation = ReservationModel.objects.create(
            branch=cls.main, guest_name="Guest", guest_phone="1", reservation_date=soon.date(),
            reservation_time=soon.time().replace(second=0, microsecond=0), number_of_guests=2, status="CONFIRMED",
        )
        reservation.tables.set([cls.t2])

        warehouse = WarehouseModel.objects.create(name="Store", branch=cls.main, is_default_sale_warehouse=True)
        unit = UnitModel.objects.create(business=cls.business, name="Piece", short_name="pc")
        bun = IngredientModel.objects.create(business=cls.business, unit=unit, name="Bun", sku="BUN", reorder_level="5")
        patty = IngredientModel.objects.create(business=cls.business, unit=unit, name="Patty", sku="PATTY", reorder_level="2")
        IngredientStockModel.objects.create(branch=cls.main, warehouse=warehouse, ingredient=bun, quantity="3", avg_cost="2.00")
        IngredientStockModel.objects.create(branch=cls.main, warehouse=warehouse, ingredient=patty, quantity="10", avg_cost="5.00")
        StockMovementModel.objects.create(branch=cls.main, warehouse=warehouse, ingredient=patty, movement_type="WASTAGE",
                                          quantity="-2", unit_cost="5.00")
        StockMovementModel.objects.create(branch=cls.main, warehouse=warehouse, ingredient=bun, movement_type="PURCHASE",
                                          quantity="10", unit_cost="2.00")

        supplier = SupplierModel.objects.create(business=cls.business, name="Fresh Farm")
        for number, purchase_status in (("PUR-1", "ORDERED"), ("PUR-2", "CANCELLED")):
            PurchaseOrderModel.objects.create(
                business=cls.business, purchase_number=number, branch=cls.main, warehouse=warehouse, supplier=supplier,
                status=purchase_status, subtotal="100.00", paid_amount="40.00",
            )

    @classmethod
    def staff_user(cls, email, role, branch):
        user = make_user(email, role)
        StaffModel.objects.create(user=user, business=cls.business, branch=branch, full_name=email, email=email,
                                  join_date="2026-01-01", role=role)
        return user

    @classmethod
    def order(cls, branch, number, subtotal, discount="0", tax="0", paid="0", status="UNPAID", order_type="DINE_IN", created_at=None):
        order = OrderModel.objects.create(
            branch=branch, order_number=number, subtotal=subtotal, discount_amount=discount, tax_amount=tax,
            paid_amount=paid, payment_status=status, order_type=order_type,
        )
        if created_at:
            OrderModel.objects.filter(pk=order.pk).update(created_at=created_at)
        return order

    @classmethod
    def item(cls, order, name, quantity, total_price, kitchen_status="PENDING"):
        OrderItemModel.objects.create(order=order, item_name=name, quantity=quantity, unit_price="0", total_price=total_price,
                                      kitchen_status=kitchen_status)

    def get(self, path, user=None, **params):
        self.client.force_authenticate(user or self.owner)
        return self.client.get(f"/api/reports/{path}/", params)

    def test_sales_report_totals_and_series(self):
        response = self.get("sales")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        data = response.data["data"]
        self.assertEqual(data["summary"]["orders"], 4)
        self.assertEqual(data["summary"]["gross_sales"], "430.00")
        self.assertEqual(data["summary"]["net_sales"], "419.00")
        self.assertEqual(data["summary"]["paid"], "239.00")
        self.assertEqual(data["summary"]["outstanding"], "180.00")
        self.assertEqual(data["summary"]["average_order_value"], "104.75")
        self.assertEqual([(row["orders"], row["net_sales"]) for row in data["series"]], [(1, "80.00"), (3, "339.00")])
        self.assertEqual({row["branch_name"]: row["net_sales"] for row in data["by_branch"]}, {"Main": "369.00", "Second": "50.00"})
        self.assertEqual({row["order_type"]: row["orders"] for row in data["by_order_type"]}, {"DINE_IN": 3, "TAKEAWAY": 1})
        today = str(timezone.localdate())
        explicit = self.get("sales", date_from=today, date_to=today).data["data"]
        self.assertEqual(explicit["summary"]["orders"], 3)
        self.assertEqual(len(self.get("sales", group_by="month").data["data"]["series"]), 1)

    def test_report_access_and_scope(self):
        manager = self.get("sales", self.manager).data["data"]
        self.assertEqual(manager["summary"]["orders"], 3)
        self.assertEqual(self.get("sales", self.manager, branch_id=self.second.pk).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.get("sales", branch_id=self.second.pk).data["data"]["summary"]["orders"], 1)
        self.assertEqual(self.get("sales", self.waiter).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.get("inventory", self.waiter).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.get("sales", self.storekeeper).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.get("inventory", self.storekeeper).status_code, status.HTTP_200_OK)
        self.assertEqual(self.get("sales", self.other_owner).data["data"]["summary"]["orders"], 0)
        self.assertEqual(self.get("sales", self.other_owner, branch_id=self.main.pk).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("business_id", self.get("sales", self.super_admin).data)
        self.assertEqual(self.get("sales", self.super_admin, business_id=self.business.pk).data["data"]["summary"]["orders"], 4)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/reports/sales/").status_code, status.HTTP_401_UNAUTHORIZED)

    def test_date_range_validation(self):
        today = timezone.localdate()
        self.assertIn("date_from", self.get("sales", date_from=today).data)
        self.assertIn("date_from", self.get("sales", date_from=today, date_to=today - timedelta(days=1)).data)
        self.assertIn("date_to", self.get("sales", date_from=today - timedelta(days=400), date_to=today).data)
        self.assertIn("group_by", self.get("sales", group_by="year").data)

    def test_payments_report(self):
        data = self.get("payments").data["data"]
        self.assertEqual(data["totals"], {"payments": 4, "completed": "239.00", "pending": "30.00", "refunded": "10.00", "failed": "0.00"})
        cash = next(row for row in data["by_method"] if row["payment_method"] == "CASH")
        self.assertEqual((cash["count"], cash["completed"]), (1, "189.00"))

    def test_top_items_skip_cancelled(self):
        by_quantity = self.get("top-items").data["data"]["items"]
        self.assertEqual([(row["item_name"], row["quantity"]) for row in by_quantity], [("Tea", 5), ("Burger - Regular", 3)])
        by_revenue = self.get("top-items", sort="revenue", limit=1).data["data"]["items"]
        self.assertEqual([(row["item_name"], row["revenue"], row["orders"]) for row in by_revenue], [("Burger - Regular", "250.00", 2)])

    def test_inventory_report(self):
        data = self.get("inventory").data["data"]
        self.assertEqual(data["stock_value"], "56.00")
        self.assertEqual([row["ingredient_name"] for row in data["low_stock"]], ["Bun"])
        self.assertEqual({row["movement_type"]: row["value"] for row in data["movements"]}, {"PURCHASE": "20.00", "WASTAGE": "-10.00"})
        self.assertEqual(data["top_wastage"][0], {
            "ingredient_id": data["top_wastage"][0]["ingredient_id"], "ingredient_name": "Patty", "unit": "pc",
            "quantity": "2.000", "value": "10.00",
        })

    def test_purchases_report_skips_cancelled(self):
        data = self.get("purchases").data["data"]
        self.assertEqual(data["summary"], {"purchase_orders": 1, "total": "100.00", "paid": "40.00", "due": "60.00"})
        self.assertEqual(data["by_supplier"][0]["supplier_name"], "Fresh Farm")

    def test_dashboard(self):
        response = self.get("dashboard")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        data = response.data["data"]
        self.assertEqual(data["currency"], {"code": "INR", "name": "Indian Rupee", "symbol": "₹"})
        self.assertEqual((data["sales_today"]["orders"], data["sales_today"]["net_sales"]), (3, "339.00"))
        self.assertEqual(data["sales_today"]["collected"], "239.00")
        self.assertEqual(data["sales_yesterday"], {"orders": 1, "net_sales": "80.00"})
        self.assertEqual(data["open_orders"], {"count": 3, "due": "220.00"})
        self.assertEqual(data["tables"], {"total": 3, "occupied": 1, "reserved": 1, "available": 1})
        self.assertEqual(data["reservations_today"]["upcoming"], 1)
        self.assertEqual(data["low_stock_count"], 1)
        self.assertEqual(data["top_items_today"][0]["item_name"], "Tea")
        self.assertEqual(set(data["kitchen"]), {"new", "accepted", "in_progress", "ready"})
