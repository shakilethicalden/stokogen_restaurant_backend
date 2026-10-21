from rest_framework.test import APITestCase

from branches.models import BranchModel, WarehouseModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, User


class WarehouseAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", email="owner@example.com", role="BUSINESS_ADMIN")
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Own")
        cls.other_business = BusinessModel.objects.create(name="Other")
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business)
        cls.second = BranchModel.objects.create(name="Second", business=cls.business)
        cls.foreign = BranchModel.objects.create(name="Foreign", business=cls.other_business)
        cls.incharge = StaffModel.objects.create(
            business=cls.business, branch=cls.branch, full_name="Incharge", email="incharge@example.com",
            join_date="2026-10-11", role="WAREHOUSE_INCHARGE",
        )

    def setUp(self):
        self.client.force_authenticate(self.owner)

    def payload(self, **overrides):
        return {"name": "Store", "branch_id": str(self.branch.pk),
                "warehouse_incharge_id": str(self.incharge.pk), **overrides}

    def test_crud_and_filters(self):
        response = self.client.post("/api/warehouses/", self.payload(is_default_sale_warehouse=True), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual(data["warehouse_incharge"]["id"], str(self.incharge.pk))
        self.assertEqual(data["business_id"], str(self.business.pk))
        url = f'/api/warehouses/{data["id"]}/'
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.put(url, self.payload(name="Updated"), format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"status": "inactive"}).status_code, 200)
        result = self.client.get(f"/api/warehouses/?branch_id={self.branch.pk}&status=inactive&search=Updated&is_default_sale_warehouse=true")
        self.assertEqual(result.data["count"], 1)
        self.assertEqual(self.client.get("/api/warehouses/?branch_id=invalid").status_code, 400)
        self.assertEqual(self.client.get("/api/warehouses/?is_default_sale_warehouse=invalid").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(WarehouseModel.objects.exists())

    def test_tenant_isolation(self):
        foreign = WarehouseModel.objects.create(name="Foreign", branch=self.foreign)
        url = f"/api/warehouses/{foreign.pk}/"
        self.assertEqual(self.client.get("/api/warehouses/").data["count"], 0)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"name": "Stolen"}).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        response = self.client.post("/api/warehouses/", self.payload(branch_id=str(self.foreign.pk)))
        self.assertEqual(response.status_code, 400)

    def test_only_business_admins_can_write(self):
        warehouse = WarehouseModel.objects.create(name="Store", branch=self.branch)
        for role in User.Role.values:
            if role == "BUSINESS_ADMIN":
                continue
            with self.subTest(role=role):
                user = User.objects.create_user(username=role, email=f"{role}@example.com", role=role)
                self.client.force_authenticate(user)
                self.assertEqual(self.client.post("/api/warehouses/", self.payload()).status_code, 403)
                self.assertEqual(self.client.patch(f"/api/warehouses/{warehouse.pk}/", {"name": "Changed"}).status_code, 403)
                self.assertEqual(self.client.delete(f"/api/warehouses/{warehouse.pk}/").status_code, 403)
                listing = self.client.get("/api/warehouses/")
                if role == "SUPER_ADMIN":
                    self.assertEqual(listing.data["count"], 1)
                else:
                    self.assertEqual(listing.status_code, 403, "Users without a staff profile in a branch have no access.")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/warehouses/").status_code, 401)

    def test_assignment_and_required_fields(self):
        for changes in ({"branch_id": None}, {"name": ""}, {"name": None},
                        {"branch_id": str(self.second.pk)}, {"status": "invalid"}):
            response = self.client.post("/api/warehouses/", self.payload(**changes), format="json")
            self.assertEqual(response.status_code, 400, response.data)
        for field, value in (("status", "inactive"), ("role", "WAITER"), ("business", self.other_business)):
            original = getattr(self.incharge, field)
            setattr(self.incharge, field, value)
            self.incharge.save()
            self.assertEqual(self.client.post("/api/warehouses/", self.payload()).status_code, 400)
            setattr(self.incharge, field, original)
            self.incharge.save()
        response = self.client.post("/api/warehouses/", self.payload(warehouse_incharge_id=None), format="json")
        self.assertEqual(response.status_code, 201)

    def test_default_constraint_and_branch_change_on_patch(self):
        first = WarehouseModel.objects.create(name="Default", branch=self.branch, is_default_sale_warehouse=True)
        second = WarehouseModel.objects.create(name="Second", branch=self.branch)
        self.assertEqual(self.client.post("/api/warehouses/", self.payload(is_default_sale_warehouse=True)).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/warehouses/{second.pk}/", {"is_default_sale_warehouse": True}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/warehouses/{first.pk}/", {"name": "Renamed"}).status_code, 200)
        other = WarehouseModel.objects.create(name="Other default", branch=self.second, is_default_sale_warehouse=True)
        self.assertEqual(self.client.patch(f"/api/warehouses/{other.pk}/", {"branch_id": str(self.branch.pk)}).status_code, 400)
        second.warehouse_incharge = self.incharge
        second.save()
        self.assertEqual(self.client.patch(f"/api/warehouses/{second.pk}/", {"branch_id": str(self.second.pk)}).status_code, 400)
        response = self.client.patch(f"/api/warehouses/{second.pk}/", {"branch_id": str(self.second.pk), "warehouse_incharge_id": None}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_branch_manager_uses_staff_ids(self):
        manager_user = User.objects.create_user(username="manager", email="manager@example.com", role="MANAGER")
        manager = StaffModel.objects.create(
            user=manager_user, business=self.business, full_name="Manager", email="manager@example.com",
            join_date="2026-10-11", role="MANAGER",
        )
        url = f"/api/branches/{self.branch.pk}/"
        response = self.client.patch(url, {"branch_manager_id": str(manager.pk)})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["branch_manager"]["id"], str(manager.pk))
        response = self.client.patch(url, {"branch_manager": str(manager.pk)}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["branch_manager"]["id"], str(manager.pk))
        self.assertEqual(self.client.patch(url, {"branch_manager_id": str(manager_user.pk)}).status_code, 400)
        self.assertEqual(self.client.patch(url, {"branch_manager_id": str(self.incharge.pk)}).status_code, 400)
        for field, value in (("status", "inactive"), ("business", self.other_business)):
            original = getattr(manager, field)
            setattr(manager, field, value)
            manager.save()
            self.assertEqual(self.client.patch(url, {"branch_manager_id": str(manager.pk)}).status_code, 400)
            setattr(manager, field, original)
            manager.save()
        manager.delete()
        self.branch.refresh_from_db()
        self.assertIsNone(self.branch.branch_manager_id)
