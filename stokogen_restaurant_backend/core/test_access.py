from rest_framework import status
from rest_framework.test import APITestCase

from branches.models import BranchModel, TableModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User

R = User.Role
ROLES = (R.MANAGER, R.CASHIER, R.WAITER, R.KITCHEN, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE)

# Endpoint -> staff roles that may read it (business admins can read everything).
READERS = {
    "/api/branches/": {R.MANAGER, R.CASHIER, R.KITCHEN, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/tables/": {R.MANAGER, R.CASHIER},
    "/api/warehouses/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/menu-items/": {R.MANAGER, R.CASHIER, R.KITCHEN, R.INVENTORY_MANAGER},
    "/api/customers/": {R.MANAGER, R.CASHIER},
    "/api/reservations/": {R.MANAGER, R.CASHIER},
    "/api/orders/": {R.MANAGER, R.CASHIER},
    "/api/payments/": {R.MANAGER, R.CASHIER},
    "/api/loyalty-settings/": {R.MANAGER, R.CASHIER},
    "/api/kitchen-tickets/": {R.MANAGER, R.KITCHEN},
    "/api/kitchen-dashboard/": {R.MANAGER, R.KITCHEN},
    "/api/suppliers/": {R.MANAGER, R.INVENTORY_MANAGER},
    "/api/supplier-payments/": {R.MANAGER, R.INVENTORY_MANAGER},
    "/api/recipe-ingredients/": {R.MANAGER, R.INVENTORY_MANAGER},
    "/api/ingredients/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/purchase-orders/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/ingredient-stocks/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/stock-movements/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/stock-adjustments/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/goods-received/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/branch-transfers/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/staff/": {R.MANAGER},
    "/api/reports/sales/": {R.MANAGER},
    "/api/reports/inventory/": {R.MANAGER, R.INVENTORY_MANAGER, R.WAREHOUSE_INCHARGE},
    "/api/reports/purchases/": {R.MANAGER, R.INVENTORY_MANAGER},
    # Everyone's own schedule and attendance.
    "/api/shifts/": set(ROLES),
    "/api/attendance/": set(ROLES),
}


class RoleAccessTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", email="owner@example.com", role=R.BUSINESS_ADMIN)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.other_branch = BranchModel.objects.create(name="Second", business=cls.business)
        cls.users = {}
        for role in ROLES:
            user = User.objects.create_user(username=role, email=f"{role.lower()}@example.com", role=role)
            StaffModel.objects.create(user=user, business=cls.business, branch=cls.branch, full_name=role.title(),
                                      email=user.email, join_date="2026-10-01", role=role)
            cls.users[role] = user

    def test_read_access_per_role(self):
        for path, readers in READERS.items():
            for role in ROLES:
                with self.subTest(path=path, role=role):
                    self.client.force_authenticate(self.users[role])
                    expected = status.HTTP_200_OK if role in readers else status.HTTP_403_FORBIDDEN
                    self.assertEqual(self.client.get(path).status_code, expected)
            with self.subTest(path=path, role="BUSINESS_ADMIN"):
                self.client.force_authenticate(self.owner)
                self.assertEqual(self.client.get(path).status_code, status.HTTP_200_OK)

    def test_waiter_has_no_restaurant_access(self):
        self.client.force_authenticate(self.users[R.WAITER])
        for path in ("/api/orders/", "/api/menu-items/", "/api/tables/", "/api/branches/", "/api/kitchen-tickets/"):
            self.assertEqual(self.client.get(path).status_code, status.HTTP_403_FORBIDDEN, path)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post("/api/attendance/clock-in/").status_code, status.HTTP_201_CREATED,
                         "Every staff member clocks themselves in.")

    def test_writes_follow_the_same_areas(self):
        ingredient_writers = {R.MANAGER, R.INVENTORY_MANAGER}
        for role in ROLES:
            with self.subTest(role=role):
                self.client.force_authenticate(self.users[role])
                response = self.client.post("/api/ingredient-units/", {"name": f"Unit {role}", "short_name": role[:3]}, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED if role in ingredient_writers else status.HTTP_403_FORBIDDEN)
                response = self.client.post("/api/customers/", {"branch_id": str(self.branch.pk), "full_name": f"Guest {role}"}, format="json")
                self.assertEqual(response.status_code,
                                 status.HTTP_201_CREATED if role in (R.MANAGER, R.CASHIER) else status.HTTP_403_FORBIDDEN)

    def test_manager_runs_their_branch_only(self):
        self.client.force_authenticate(self.users[R.MANAGER])
        table = self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "T1", "capacity": 4}, format="json")
        self.assertEqual(table.status_code, status.HTTP_201_CREATED, table.data)
        self.assertIn("branch_id", self.client.post("/api/tables/", {"branch_id": str(self.other_branch.pk), "table_number": "X1",
                                                                     "capacity": 4}, format="json").data)
        category = self.client.post("/api/menu-categories/", {"branch_id": str(self.branch.pk), "name": "Drinks"}, format="json")
        self.assertEqual(category.status_code, status.HTTP_201_CREATED, category.data)
        self.assertEqual(self.client.patch(f"/api/branches/{self.branch.pk}/", {"phone_number": "017"}, format="json").status_code,
                         status.HTTP_200_OK)
        self.assertEqual(self.client.patch(f"/api/branches/{self.other_branch.pk}/", {"phone_number": "017"}, format="json").status_code,
                         status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post("/api/branches/", {"name": "New"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f"/api/branches/{self.branch.pk}/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch("/api/businesses/me/", {"name": "Mine"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch("/api/loyalty-settings/", {"is_enabled": True}, format="json").status_code, status.HTTP_403_FORBIDDEN)

        staff = {"full_name": "New Cook", "branch_id": str(self.branch.pk), "email": "newcook@example.com", "join_date": "2026-10-01"}
        self.assertEqual(self.client.post("/api/staff/", {**staff, "role": "KITCHEN"}, format="json").status_code, status.HTTP_201_CREATED)
        response = self.client.post("/api/staff/", {**staff, "email": "boss@example.com", "role": "BUSINESS_ADMIN"}, format="json")
        self.assertIn("Only the business admin", str(response.data))

    def test_manager_also_runs_branches_they_manage(self):
        manager = StaffModel.objects.get(user=self.users[R.MANAGER])
        self.other_branch.branch_manager = manager
        self.other_branch.save()
        self.client.force_authenticate(self.users[R.MANAGER])
        TableModel.objects.create(branch=self.other_branch, table_number="S1", capacity=2)
        self.assertEqual(self.client.get("/api/branches/").data["count"], 2)
        self.assertEqual(self.client.get("/api/tables/").data["count"], 1)

    def test_staff_see_only_their_branch(self):
        TableModel.objects.create(branch=self.branch, table_number="M1", capacity=2)
        TableModel.objects.create(branch=self.other_branch, table_number="S1", capacity=2)
        self.client.force_authenticate(self.users[R.CASHIER])
        self.assertEqual([row["table_number"] for row in self.client.get("/api/tables/").data["data"]], ["M1"])
        self.assertEqual(self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "M2", "capacity": 2},
                                          format="json").status_code, status.HTTP_403_FORBIDDEN, "Cashiers read tables but do not change them.")

    def test_inactive_staff_lose_access(self):
        StaffModel.objects.filter(user=self.users[R.CASHIER]).update(status="inactive")
        self.client.force_authenticate(User.objects.get(pk=self.users[R.CASHIER].pk))  # as a new request loads it
        self.assertEqual(self.client.get("/api/orders/").status_code, status.HTTP_403_FORBIDDEN)
