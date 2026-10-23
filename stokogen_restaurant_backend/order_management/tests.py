from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from kitchen_management.models import KitchenTicketModel
from menu_management.models import MenuCategory, MenuItem, MenuItemAddon, MenuItemVariant
from order_management.models import CustomerModel, OrderModel, ReservationModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User

FUTURE_DATE = str(timezone.localdate() + timedelta(days=3))


class CustomerAndReservationAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.other_owner = User.objects.create_user(username="other@example.com", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        # The branch staff member who takes orders and payments.
        cls.staff_user = User.objects.create_user(username="cashier@example.com", email="cashier@example.com", role=User.Role.CASHIER)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(owner=cls.other_owner, name="Other Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.second_branch = BranchModel.objects.create(name="Second", business=cls.business)
        cls.other_branch = BranchModel.objects.create(name="Other", business=cls.other_business)
        cls.staff = StaffModel.objects.create(
            user=cls.staff_user, business=cls.business, branch=cls.branch, full_name="Cashier",
            email="cashier@example.com", join_date="2026-10-11", role=StaffModel.Role.CASHIER,
        )
        cls.table_one = TableModel.objects.create(branch=cls.branch, table_number="T1", capacity=2)
        cls.table_two = TableModel.objects.create(branch=cls.branch, table_number="T2", capacity=4)
        cls.other_table = TableModel.objects.create(branch=cls.other_branch, table_number="O1", capacity=4)
        cls.waiter = StaffModel.objects.create(
            business=cls.business, branch=cls.branch, full_name="Order Waiter",
            email="order-waiter@example.com", join_date="2026-10-11", role=StaffModel.Role.WAITER,
        )
        cls.category = MenuCategory.objects.create(branch=cls.branch, name="Main")
        cls.menu_item = MenuItem.objects.create(
            category=cls.category, name="Burger", sku="BURGER-1", preparation_time=15,
        )
        cls.variant = MenuItemVariant.objects.create(
            food_item=cls.menu_item, name="Regular", sku="BURGER-REG", base_price="100.00", is_default=True,
        )
        cls.addon = MenuItemAddon.objects.create(food_item=cls.menu_item, name="Cheese", price="10.00")

    def customer_payload(self, **overrides):
        data = {
            "branch_id": str(self.branch.pk),
            "full_name": "Customer One",
            "email": "customer@example.com",
            "phone": "01700000001",
            "address": "42 Food Street",
        }
        data.update(overrides)
        return data

    def reservation_payload(self, customer, **overrides):
        data = {
            "branch_id": str(self.branch.pk),
            "customer_id": str(customer.pk),
            "table_ids": [str(self.table_one.pk), str(self.table_two.pk)],
            "guest_name": "Walk In Guest",
            "guest_phone": "01700000009",
            "reservation_date": FUTURE_DATE,
            "reservation_time": "19:30:00",
            "number_of_guests": 5,
            "status": ReservationModel.Status.CONFIRMED,
            "source": ReservationModel.Source.PHONE,
            "note": "Window side",
        }
        data.update(overrides)
        return data

    def test_business_admin_can_crud_customers(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/customers/", self.customer_payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        customer_id = response.data["data"]["id"]
        self.assertEqual(response.data["data"]["branch"]["id"], str(self.branch.pk))
        self.assertEqual(response.data["data"]["loyalty_points"], 0)
        self.assertEqual(self.client.get("/api/customers/").data["count"], 1)
        self.assertEqual(self.client.patch(f"/api/customers/{customer_id}/", {"address": "Updated Address"}).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/customers/{customer_id}/").status_code, 200)

    def test_customer_branch_scope_and_duplicate_validation(self):
        CustomerModel.objects.create(branch=self.branch, full_name="Existing", email="customer@example.com", phone="01700000001")
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post("/api/customers/", self.customer_payload()).status_code, 400)
        self.assertEqual(self.client.post("/api/customers/", self.customer_payload(email="new@example.com")).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/api/customers/",
                self.customer_payload(branch_id=str(self.other_branch.pk), email="other@example.com", phone="01700000002"),
            ).status_code,
            400,
        )

    def test_staff_can_manage_own_branch_customers_only(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Own")
        foreign = CustomerModel.objects.create(branch=self.second_branch, full_name="Foreign")
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.get("/api/customers/").data["count"], 1)
        self.assertEqual(self.client.get(f"/api/customers/{customer.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/customers/{foreign.pk}/").status_code, 404)
        self.assertEqual(self.client.post("/api/customers/", self.customer_payload(), format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/customers/", self.customer_payload(branch_id=str(self.second_branch.pk)), format="json").status_code, 400)

    def test_super_admin_read_only(self):
        CustomerModel.objects.create(branch=self.branch, full_name="Own")
        self.client.force_authenticate(self.super_admin)
        self.assertEqual(self.client.get("/api/customers/").data["count"], 1)
        self.assertEqual(self.client.post("/api/customers/", self.customer_payload(), format="json").status_code, 403)

    def test_reservation_multiple_tables_and_table_status_sync(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Customer")
        self.client.force_authenticate(self.owner)
        soon = timezone.localtime() + timedelta(minutes=10)
        response = self.client.post(
            "/api/reservations/",
            self.reservation_payload(customer, reservation_date=str(soon.date()), reservation_time=soon.strftime("%H:%M:00")),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(response.data["data"]["tables"]), 2)
        self.assertEqual(response.data["data"]["total_table_capacity"], 6)
        self.assertEqual({t["status"] for t in response.data["data"]["tables"]}, {TableModel.TableStatus.RESERVED})
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.AVAILABLE)

        response = self.client.patch(
            f'/api/reservations/{response.data["data"]["id"]}/',
            {"status": ReservationModel.Status.CANCELLED},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual({t["status"] for t in response.data["data"]["tables"]}, {TableModel.TableStatus.AVAILABLE})

    def test_reservation_validation(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Customer")
        other_customer = CustomerModel.objects.create(branch=self.other_branch, full_name="Other")
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.client.post(
                "/api/reservations/",
                self.reservation_payload(customer, table_ids=[str(self.table_one.pk)], number_of_guests=5),
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(self.client.post("/api/reservations/", self.reservation_payload(other_customer), format="json").status_code, 400)
        self.assertEqual(
            self.client.post("/api/reservations/", self.reservation_payload(customer, table_ids=[str(self.other_table.pk)]), format="json").status_code,
            400,
        )
        response = self.client.post(
            "/api/reservations/",
            self.reservation_payload(customer, table=str(self.table_two.pk), number_of_guests=4, source="walik_in"),
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["source"], ReservationModel.Source.WALK_IN)

    def test_reservation_can_use_guest_details_without_customer_or_tables(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            "/api/reservations/",
            {
                "branch_id": str(self.branch.pk),
                "guest_name": "Guest Booker",
                "guest_phone": "01700000010",
                "reservation_date": FUTURE_DATE,
                "reservation_time": "20:00:00",
                "number_of_guests": 3,
                "source": ReservationModel.Source.WEB,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["data"]["customer"])
        self.assertEqual(response.data["data"]["tables"], [])
        self.assertEqual(response.data["data"]["guest_name"], "Guest Booker")
        self.assertEqual(response.data["data"]["guest_phone"], "01700000010")

        response = self.client.patch(
            f'/api/reservations/{response.data["data"]["id"]}/',
            {"table_ids": [str(self.table_two.pk)]},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["data"]["tables"]), 1)
        # Three days ahead is outside the hold window, so the table stays available for walk-ins.
        self.assertEqual(response.data["data"]["tables"][0]["status"], TableModel.TableStatus.AVAILABLE)

    def test_reservation_requires_customer_or_guest_details(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            "/api/reservations/",
            {
                "branch_id": str(self.branch.pk),
                "reservation_date": FUTURE_DATE,
                "reservation_time": "20:00:00",
                "number_of_guests": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def serve(self, order_id):
        KitchenTicketModel.objects.filter(order_id=order_id).update(status=KitchenTicketModel.Status.SERVED)

    def order_payload(self, customer=None, **overrides):
        data = {
            "branch_id": str(self.branch.pk),
            "customer_id": str(customer.pk) if customer else None,
            "table_ids": [str(self.table_one.pk)],
            "waiter_id": str(self.waiter.pk),
            "guest_count": 2,
            "order_type": OrderModel.OrderType.DINE_IN,
            "discount_amount": "5.00",
            "tax_amount": "2.00",
            "service_charge": "3.00",
            "delivery_charge": "0.00",
            "paid_amount": "50.00",
            "notes": "No onion",
            "items": [
                {
                    "menu_item_id": str(self.menu_item.pk),
                    "variant_id": str(self.variant.pk),
                    "quantity": 2,
                    "note": "Well done",
                    "addons": [{"addon_id": str(self.addon.pk)}],
                }
            ],
        }
        data.update(overrides)
        return data

    def test_business_admin_can_create_order_with_items_and_addons(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Order Customer")
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/orders/", self.order_payload(customer), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertRegex(data["order_number"], r"^ORD-\d{8}-0001$")
        self.assertEqual(data["subtotal"], "220.00")
        self.assertEqual(data["payable_amount"], "220.00")
        self.assertEqual(data["payment_status"], OrderModel.PaymentStatus.PARTIAL)
        self.assertEqual(data["tables"][0]["status"], TableModel.TableStatus.OCCUPIED)
        self.assertEqual(data["order_by"]["id"], str(self.owner.pk))
        self.assertEqual(data["items"][0]["item_name"], "Burger - Regular")
        self.assertEqual(data["items"][0]["unit_price"], "100.00")
        self.assertEqual(data["items"][0]["total_price"], "220.00")
        self.assertEqual(data["items"][0]["addons"][0]["name"], "Cheese")
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)

    def test_order_number_is_serial_per_branch_and_paid_creation_occupies_table(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Order Customer")
        self.client.force_authenticate(self.owner)
        first = self.client.post("/api/orders/", self.order_payload(customer, paid_amount="0.00"), format="json")
        second = self.client.post("/api/orders/", self.order_payload(customer, table_ids=[str(self.table_two.pk)], paid_amount="220.00"), format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertTrue(first.data["data"]["order_number"].endswith("0001"))
        self.assertTrue(second.data["data"]["order_number"].endswith("0002"))
        self.assertEqual(second.data["data"]["payment_status"], OrderModel.PaymentStatus.PAID)
        self.assertEqual(first.data["data"]["tables"][0]["status"], TableModel.TableStatus.OCCUPIED)
        self.assertEqual(second.data["data"]["tables"][0]["status"], TableModel.TableStatus.OCCUPIED)
        self.table_two.refresh_from_db()
        self.assertEqual(self.table_two.status, TableModel.TableStatus.OCCUPIED)

    def test_occupied_table_blocks_new_order_until_released(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Order Customer")
        self.client.force_authenticate(self.owner)
        first = self.client.post("/api/orders/", self.order_payload(customer, paid_amount="0.00"), format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)

        blocked = self.client.post("/api/orders/", self.order_payload(customer, paid_amount="0.00"), format="json")
        self.assertEqual(blocked.status_code, 400, blocked.data)
        self.assertIn("table_ids", blocked.data)

        release_url = f'/api/orders/{first.data["data"]["id"]}/release-table/'
        not_served = self.client.post(release_url, format="json")
        self.assertEqual(not_served.status_code, 400, not_served.data)
        self.assertIn("Tables can be released after it is served", not_served.data["detail"])
        table_url = f"/api/tables/{self.table_one.pk}/"
        self.assertIn("status", self.client.patch(table_url, {"status": "AVAILABLE"}, format="json").data)
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.OCCUPIED)

        KitchenTicketModel.objects.filter(order_id=first.data["data"]["id"]).update(status=KitchenTicketModel.Status.READY)
        self.assertEqual(self.client.post(release_url, format="json").status_code, 400, "READY is not served yet.")
        self.serve(first.data["data"]["id"])
        release = self.client.post(release_url, format="json")
        self.assertEqual(release.status_code, 200, release.data)
        self.assertEqual(release.data["data"]["table_status"], TableModel.TableStatus.AVAILABLE)
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, TableModel.TableStatus.AVAILABLE)

        second = self.client.post("/api/orders/", self.order_payload(customer, paid_amount="0.00"), format="json")
        self.assertEqual(second.status_code, 201, second.data)

    def test_order_validation(self):
        customer = CustomerModel.objects.create(branch=self.branch, full_name="Order Customer")
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.client.post("/api/orders/", self.order_payload(customer, table_ids=[str(self.other_table.pk)]), format="json").status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/orders/", self.order_payload(customer, items=[]), format="json").status_code,
            400,
        )
        response = self.client.post(
            "/api/reservations/",
            {
                "branch_id": str(self.branch.pk),
                "guest_name": "Guest Booker",
                "reservation_date": FUTURE_DATE,
                "reservation_time": "20:00:00",
                "number_of_guests": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)


class MultiTableOrderAPITests(APITestCase):
    setUpTestData = classmethod(CustomerAndReservationAPITests.setUpTestData.__func__)
    order_payload = CustomerAndReservationAPITests.order_payload

    def multi_payload(self, **overrides):
        payload = self.order_payload(paid_amount="0.00")
        payload["table_ids"] = [str(self.table_one.pk), str(self.table_two.pk)]
        payload["guest_count"] = 6
        payload.update(overrides)
        return payload

    def test_multiple_tables_payment_filter_and_release(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/orders/", self.multi_payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual(len(data["tables"]), 2)
        self.assertTrue(all(t["status"] == "OCCUPIED" for t in data["tables"]))
        order_url = f'/api/orders/{data["id"]}/'
        payment = self.client.post("/api/payments/", {
            "order_id": data["id"], "amount": data["payable_amount"], "payment_method": "CASH",
        }, format="json")
        self.assertEqual(payment.status_code, 201, payment.data)
        detail = self.client.get(order_url).data["data"]
        self.assertEqual(detail["payment_status"], "PAID")
        self.assertTrue(all(t["status"] == "OCCUPIED" for t in detail["tables"]))
        for table in (self.table_one, self.table_two):
            table.refresh_from_db()
            self.assertEqual(table.status, "OCCUPIED")
            self.assertEqual(self.client.get(f"/api/orders/?table_id={table.pk}").data["count"], 1)
        KitchenTicketModel.objects.filter(order_id=data["id"]).update(status=KitchenTicketModel.Status.SERVED)
        released = self.client.post(f"{order_url}release-table/", format="json")
        self.assertEqual(released.status_code, 200, released.data)
        self.assertEqual(len(released.data["data"]["table_ids"]), 2)
        self.assertTrue(all(t["status"] == "AVAILABLE" for t in self.client.get(order_url).data["data"]["tables"]))

    def test_multi_table_validation_is_atomic(self):
        self.client.force_authenticate(self.owner)
        for table_ids in ([], [str(self.table_one.pk)] * 2, [str(self.table_one.pk), str(self.other_table.pk)]):
            response = self.client.post("/api/orders/", self.multi_payload(table_ids=table_ids), format="json")
            self.assertEqual(response.status_code, 400, response.data)
        self.table_two.status = "OCCUPIED"
        self.table_two.save()
        response = self.client.post("/api/orders/", self.multi_payload(), format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(OrderModel.objects.count(), 0)
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, "AVAILABLE")

    def test_change_tables_and_delete_release_all_selected_tables(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post("/api/orders/", self.multi_payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        url = f'/api/orders/{response.data["data"]["id"]}/'
        third = TableModel.objects.create(branch=self.branch, table_number="T3", capacity=4)
        response = self.client.patch(url, {"table_ids": [str(self.table_two.pk), str(third.pk)]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual({t["id"] for t in response.data["data"]["tables"]}, {str(self.table_two.pk), str(third.pk)})
        self.assertTrue(all(t["status"] == "OCCUPIED" for t in response.data["data"]["tables"]))
        self.table_one.refresh_from_db()
        self.assertEqual(self.table_one.status, "AVAILABLE")
        self.assertEqual(self.client.delete(url).status_code, 200)
        for table in (self.table_two, third):
            table.refresh_from_db()
            self.assertEqual(table.status, "AVAILABLE")
