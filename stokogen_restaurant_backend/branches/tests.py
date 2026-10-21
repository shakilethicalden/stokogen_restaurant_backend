from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from users_auth.models import BusinessModel, PlanLimitModel, PlanModel, User


class BranchAndTableAPITests(APITestCase):
    def setUp(self):
        self.super_admin = User.objects.create_user(
            username="superadmin@example.com",
            email="superadmin@example.com",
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
            plan_order_id=1,
        )
        self.business = BusinessModel.objects.create(
            owner=self.business_admin,
            name="Owner Restaurant",
            contact_person="Owner",
            address="123 Owner Street",
            phone_number="01711111111",
            email="owner-restaurant@example.com",
            plan=self.plan,
        )
        self.other_business = BusinessModel.objects.create(
            owner=self.other_business_admin,
            name="Other Restaurant",
            contact_person="Other Owner",
            address="456 Other Street",
            phone_number="01722222222",
            email="other-restaurant@example.com",
            plan=self.plan,
        )
        self.other_branch = BranchModel.objects.create(
            business=self.other_business,
            name="Other Branch",
            address="Other Address",
            phone_number="01733333333",
        )

    def test_business_admin_can_create_own_branch_and_table(self):
        self.client.force_authenticate(user=self.business_admin)

        branch_response = self.client.post(
            "/api/branches/",
            {
                "name": "Main Branch",
                "address": "42 Food Street",
                "phone_number": "01700000001",
                "opening_time": "09:00:00",
                "closing_time": "22:00:00",
                "vat_tax_percentage": "5.00",
                "map_url": "https://maps.example.com/main",
                "status": "active",
            },
            format="json",
        )

        self.assertEqual(branch_response.status_code, status.HTTP_201_CREATED)
        branch_data = branch_response.data["data"]
        self.assertEqual(branch_data["business_id"], str(self.business.id))
        self.assertEqual(branch_data["name"], "Main Branch")

        table_response = self.client.post(
            "/api/tables/",
            {
                "branch_id": branch_data["id"],
                "table_number": "T1",
                "capacity": 4,
                "status": TableModel.TableStatus.AVAILABLE,
                "table_location": TableModel.TableLocation.VIP,
            },
            format="json",
        )

        self.assertEqual(table_response.status_code, status.HTTP_201_CREATED)
        table_data = table_response.data["data"]
        self.assertEqual(table_data["business_id"], str(self.business.id))
        self.assertEqual(table_data["table_number"], "T1")
        self.assertEqual(table_data["status"], TableModel.TableStatus.AVAILABLE)
        self.assertEqual(table_data["table_location"], TableModel.TableLocation.VIP)

    def test_super_admin_cannot_create_branch_or_table(self):
        self.client.force_authenticate(user=self.super_admin)

        branch_response = self.client.post(
            "/api/branches/",
            {"name": "Blocked Branch"},
            format="json",
        )
        self.assertEqual(branch_response.status_code, status.HTTP_403_FORBIDDEN)

        table_response = self.client.post(
            "/api/tables/",
            {"branch_id": str(self.other_branch.id), "table_number": "A1", "capacity": 2},
            format="json",
        )
        self.assertEqual(table_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_business_admin_cannot_create_table_for_other_business_branch(self):
        self.client.force_authenticate(user=self.business_admin)

        response = self.client.post(
            "/api/tables/",
            {
                "branch_id": str(self.other_branch.id),
                "table_number": "X1",
                "capacity": 2,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_visibility(self):
        BranchModel.objects.create(
            business=self.business,
            name="Owner Branch",
            address="Owner Address",
            phone_number="01744444444",
        )

        self.client.force_authenticate(user=self.business_admin)
        owner_response = self.client.get("/api/branches/")
        self.assertEqual(owner_response.status_code, status.HTTP_200_OK)
        self.assertEqual(owner_response.data["count"], 1)

        self.client.force_authenticate(user=self.super_admin)
        super_response = self.client.get("/api/branches/")
        self.assertEqual(super_response.status_code, status.HTTP_200_OK)
        self.assertEqual(super_response.data["count"], 2)

    def test_plan_limits_are_enforced_on_create(self):
        PlanLimitModel.objects.create(
            plan=self.plan,
            code="branches",
            label="Branches",
            limit_value=0,
        )
        self.client.force_authenticate(user=self.business_admin)

        response = self.client.post(
            "/api/branches/",
            {"name": "Blocked By Plan"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_branch_staff_can_read_own_branch_and_tables(self):
        from staff_management.models import StaffModel

        branch = BranchModel.objects.create(business=self.business, name="Main")
        second = BranchModel.objects.create(business=self.business, name="Second")
        TableModel.objects.create(branch=branch, table_number="T1", capacity=4)
        TableModel.objects.create(branch=second, table_number="S1", capacity=4)
        TableModel.objects.create(branch=self.other_branch, table_number="O1", capacity=4)
        cashier = User.objects.create_user(username="cashier@example.com", email="cashier@example.com", role=User.Role.CASHIER)
        staff = StaffModel.objects.create(user=cashier, business=self.business, branch=branch, full_name="Cashier",
                                          email=cashier.email, join_date="2026-10-01", role="CASHIER")
        waiter = User.objects.create_user(username="waiter@example.com", email="waiter@example.com", role=User.Role.WAITER)
        StaffModel.objects.create(user=waiter, business=self.business, branch=branch, full_name="Waiter",
                                  email=waiter.email, join_date="2026-10-01", role="WAITER")
        self.client.force_authenticate(waiter)
        self.assertEqual(self.client.get("/api/tables/").status_code, status.HTTP_403_FORBIDDEN, "Waiters have no access.")
        self.client.force_authenticate(cashier)
        self.assertEqual([row["name"] for row in self.client.get("/api/branches/").data["data"]], ["Main"])
        self.assertEqual([row["table_number"] for row in self.client.get("/api/tables/").data["data"]], ["T1"])
        self.assertEqual(self.client.get(f"/api/branches/{second.pk}/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post("/api/tables/", {"branch_id": str(branch.pk), "table_number": "T9", "capacity": 2}).status_code,
                         status.HTTP_403_FORBIDDEN, "Staff can read but not change tables.")
        self.assertEqual(self.client.patch(f"/api/branches/{branch.pk}/", {"name": "Renamed"}).status_code, status.HTTP_403_FORBIDDEN)
        staff.status = "inactive"
        staff.save()
        self.assertEqual(self.client.get("/api/tables/").status_code, status.HTTP_403_FORBIDDEN)
