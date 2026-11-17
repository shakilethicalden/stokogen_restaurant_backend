from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from kitchen_management.models import (
    KitchenItemStatusLogModel,
    KitchenTicketItemAssignmentModel,
    KitchenTicketItemModel,
    KitchenTicketModel,
)
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant
from order_management.models import CustomerModel, OrderItemModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


class KitchenManagementAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        cls.kitchen_user = User.objects.create_user(username="cook@example.com", email="cook@example.com", role=User.Role.KITCHEN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.table = TableModel.objects.create(branch=cls.branch, table_number="T1", capacity=4)
        cls.customer = CustomerModel.objects.create(branch=cls.branch, full_name="Customer")
        cls.waiter = StaffModel.objects.create(
            business=cls.business,
            branch=cls.branch,
            full_name="Waiter",
            email="waiter@example.com",
            join_date="2026-10-13",
            role=StaffModel.Role.WAITER,
        )
        cls.kitchen_staff = StaffModel.objects.create(
            user=cls.kitchen_user,
            business=cls.business,
            branch=cls.branch,
            full_name="Cook",
            email="cook@example.com",
            join_date="2026-10-13",
            role=StaffModel.Role.KITCHEN,
        )
        cls.category = MenuCategory.objects.create(branch=cls.branch, name="Main")
        cls.menu_item = MenuItem.objects.create(category=cls.category, name="Burger", sku="K-BURGER", preparation_time=15)
        cls.variant = MenuItemVariant.objects.create(food_item=cls.menu_item, name="Regular", sku="K-BURGER-REG", base_price="100.00", is_default=True)

    def order_payload(self):
        return {
            "branch_id": str(self.branch.pk),
            "customer_id": str(self.customer.pk),
            "table_ids": [str(self.table.pk)],
            "waiter_id": str(self.waiter.pk),
            "guest_count": 2,
            "order_type": "DINE_IN",
            "items": [{"menu_item_id": str(self.menu_item.pk), "variant_id": str(self.variant.pk), "quantity": 2}],
        }

    def create_order(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/orders/", self.order_payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response.data["data"]

    def test_order_create_generates_kitchen_ticket(self):
        order = self.create_order()

        ticket = KitchenTicketModel.objects.get(order_id=order["id"])
        self.assertTrue(ticket.ticket_number.startswith("KIT-"))
        self.assertEqual(ticket.status, KitchenTicketModel.Status.NEW)
        self.assertEqual(ticket.items.count(), 1)
        item = ticket.items.first()
        self.assertEqual(item.item_name, "Burger - Regular")
        self.assertEqual(item.quantity, 2)

        response = self.client.get("/api/kitchen-tickets/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["data"][0]
        self.assertEqual((row["order_type"], row["tables"], row["guest_count"]),
                         ("DINE_IN", [{"id": str(self.table.pk), "table_number": "T1"}], 2))
        self.assertEqual(row["waiter"], {"id": str(self.waiter.pk), "full_name": self.waiter.full_name})
        detail = self.client.get(f"/api/kitchen-tickets/{ticket.pk}/").data["data"]
        self.assertEqual(detail["tables"][0]["table_number"], "T1")

    def test_staff_assignment_and_item_status_actions(self):
        self.create_order()
        ticket = KitchenTicketModel.objects.get()
        item = ticket.items.get()
        self.client.force_authenticate(self.owner)

        assign_ticket = self.client.post(
            f"/api/kitchen-tickets/{ticket.pk}/assign-staff/",
            {"staff_id": str(self.kitchen_staff.pk), "note": "Lead cook"},
            format="json",
        )
        self.assertEqual(assign_ticket.status_code, 200, assign_ticket.data)
        self.assertEqual(assign_ticket.data["data"]["assignments"][0]["staff"]["id"], str(self.kitchen_staff.pk))

        assign_item = self.client.post(
            f"/api/kitchen-ticket-items/{item.pk}/assign-staff/",
            {"staff_id": str(self.kitchen_staff.pk), "note": "Prepare burger"},
            format="json",
        )
        self.assertEqual(assign_item.status_code, 200, assign_item.data)
        self.assertEqual(KitchenTicketItemAssignmentModel.objects.filter(ticket_item=item, staff=self.kitchen_staff, is_active=True).count(), 1)

        start = self.client.post(f"/api/kitchen-ticket-items/{item.pk}/start/", {"note": "Started cooking"}, format="json")
        self.assertEqual(start.status_code, 200, start.data)
        item.refresh_from_db()
        ticket.refresh_from_db()
        self.assertEqual(item.status, KitchenTicketItemModel.Status.PREPARING)
        self.assertEqual(ticket.status, KitchenTicketModel.Status.IN_PROGRESS)
        self.assertEqual(OrderItemModel.objects.get(pk=item.order_item_id).kitchen_status, OrderItemModel.KitchenStatus.PREPARING)

        ready = self.client.post(f"/api/kitchen-ticket-items/{item.pk}/mark-ready/", {"note": "Ready for pickup"}, format="json")
        self.assertEqual(ready.status_code, 200, ready.data)
        item.refresh_from_db()
        ticket.refresh_from_db()
        self.assertEqual(item.status, KitchenTicketItemModel.Status.READY)
        self.assertEqual(ticket.status, KitchenTicketModel.Status.READY)
        self.assertEqual(KitchenItemStatusLogModel.objects.filter(ticket_item=item).count(), 2)

    def test_kitchen_dashboard_and_super_admin_write_denial(self):
        self.create_order()
        response = self.client.get(f"/api/kitchen-dashboard/?branch_id={self.branch.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["new_tickets"], 1)
        self.assertEqual(self.client.post("/api/kitchen-dashboard/", {}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        self.client.force_authenticate(self.super_admin)
        ticket = KitchenTicketModel.objects.get()
        denied = self.client.post(f"/api/kitchen-tickets/{ticket.pk}/start/", {"note": "Denied"}, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
