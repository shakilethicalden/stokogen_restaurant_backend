from django.core import mail
from rest_framework.test import APITestCase

from branches.models import BranchModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, PlanLimitModel, PlanModel, User
from users_auth.tests import emailed_password


class StaffAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        cls.manager = User.objects.create_user(username="manager", email="manager@example.com", role=User.Role.MANAGER)
        cls.business = BusinessModel.objects.create(owner=cls.owner, name="Restaurant")
        cls.other_business = BusinessModel.objects.create(name="Other restaurant")
        cls.manager_staff = StaffModel.objects.create(
            user=cls.manager, business=cls.business, full_name="Manager", email=cls.manager.email,
            role="MANAGER", join_date="2026-10-11",
        )
        cls.branch = BranchModel.objects.create(name="Main", business=cls.business, branch_manager=cls.manager_staff)
        cls.other_branch = BranchModel.objects.create(name="Other", business=cls.other_business)
        cls.unmanaged_branch = BranchModel.objects.create(name="Second", business=cls.business)

    def payload(self, **overrides):
        data = {"full_name": "Test Staff", "email": "staff@example.com", "join_date": "2026-10-11",
                "branch_id": str(self.branch.pk), "role": "WAITER"}
        data.update(overrides)
        return data

    def create_staff(self, **overrides):
        data = {"business": self.business, "branch": self.branch, "full_name": "Existing",
                "email": "existing@example.com", "join_date": "2026-10-11"}
        data.update(overrides)
        return StaffModel.objects.create(**data)

    def test_admin_and_assigned_manager_can_create(self):
        for index, user in enumerate((self.owner, self.manager)):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user)
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post("/api/staff/", self.payload(email=f"staff{index}@example.com",
                        business_id=str(self.other_business.pk)), format="json")
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(response.data["data"]["business_id"], str(self.business.pk))
                self.assertIsNotNone(response.data["data"]["user_id"])
                staff_user = User.objects.get(pk=response.data["data"]["user_id"])
                self.assertEqual(staff_user.email, f"staff{index}@example.com")
                self.assertEqual(staff_user.username, f"staff{index}@example.com")
                self.assertEqual(staff_user.role, "WAITER")
                self.assertTrue(staff_user.must_change_password)
                self.assertEqual(mail.outbox[-1].to, [f"staff{index}@example.com"])
                self.assertIn("waiter account has been created for you at Restaurant", mail.outbox[-1].body)
                self.assertTrue(staff_user.check_password(emailed_password(mail.outbox[-1])))
                self.assertFalse(staff_user.check_password("12345678"))

    def test_other_roles_and_unassigned_manager_cannot_write(self):
        staff = self.create_staff()
        for role in User.Role.values:
            if role == User.Role.BUSINESS_ADMIN:
                continue
            with self.subTest(role=role):
                user = User.objects.create_user(username=role, email=f"{role}@example.com", role=role)
                self.client.force_authenticate(user)
                self.assertEqual(self.client.post("/api/staff/", self.payload(), format="json").status_code, 403)
                self.assertEqual(self.client.patch(f"/api/staff/{staff.pk}/", {"status": "inactive"}).status_code, 403)
                self.assertEqual(self.client.delete(f"/api/staff/{staff.pk}/").status_code, 403)

    def test_anonymous_and_admin_without_business_are_denied(self):
        self.assertEqual(self.client.post("/api/staff/", self.payload()).status_code, 401)
        user = User.objects.create_user(username="orphan", role=User.Role.BUSINESS_ADMIN)
        self.client.force_authenticate(user)
        self.assertEqual(self.client.post("/api/staff/", self.payload()).status_code, 403)

    def test_branch_scope_and_missing_branch(self):
        for user in (self.owner, self.manager):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post("/api/staff/", self.payload(branch_id=str(self.other_branch.pk))).status_code, 400)
        self.assertEqual(self.client.post("/api/staff/", self.payload(branch_id=str(self.unmanaged_branch.pk))).status_code, 400)
        self.assertEqual(self.client.post("/api/staff/", self.payload(branch_id=None), format="json").status_code, 400)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post("/api/staff/", self.payload(branch_id=None), format="json").status_code, 201)

    def test_crud_and_visibility(self):
        staff = self.create_staff()
        foreign = self.create_staff(business=self.other_business, branch=self.other_branch, email="foreign@example.com")
        for user in (self.owner, self.manager):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/staff/").data["count"], 2 if user == self.owner else 1)
            self.assertEqual(self.client.get(f"/api/staff/{foreign.pk}/").status_code, 404)
            self.assertEqual(self.client.patch(f"/api/staff/{foreign.pk}/", {"full_name": "Stolen"}).status_code, 404)
            self.assertEqual(self.client.delete(f"/api/staff/{foreign.pk}/").status_code, 404)
        url = f"/api/staff/{staff.pk}/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.patch(url, {"status": "inactive"}).status_code, 200)
        self.assertEqual(self.client.put(url, self.payload(), format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"branch_id": str(self.unmanaged_branch.pk)}).status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(StaffModel.objects.filter(pk=staff.pk).exists())

    def test_manager_cannot_access_other_branch_in_same_business(self):
        staff = self.create_staff(branch=self.unmanaged_branch)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get("/api/staff/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/staff/{staff.pk}/").status_code, 404)

    def test_inactive_manager_staff_cannot_manage_staff(self):
        self.manager_staff.status = "inactive"
        self.manager_staff.save()
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get("/api/staff/").status_code, 403)
        self.assertEqual(self.client.post("/api/staff/", self.payload()).status_code, 403)

    def test_validation_and_duplicate_email(self):
        staff = self.create_staff()
        self.client.force_authenticate(self.owner)
        for payload in (self.payload(email="EXISTING@example.com"), self.payload(role="SUPER_ADMIN"),
                        self.payload(email="invalid"), self.payload(join_date="invalid")):
            self.assertEqual(self.client.post("/api/staff/", payload).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/staff/{staff.pk}/", {"full_name": "Renamed"}).status_code, 200)
        other = self.create_staff(email="another@example.com")
        self.assertEqual(self.client.patch(f"/api/staff/{other.pk}/", {"email": staff.email}).status_code, 400)
        self.assertEqual(self.client.get("/api/staff/?branch_id=invalid").status_code, 400)

    def test_plan_staff_limit(self):
        plan = PlanModel.objects.create(name="Starter", price=10)
        self.business.plan = plan
        self.business.save()
        PlanLimitModel.objects.create(plan=plan, code="staffs", label="Staffs", limit_value=0)
        for user in (self.owner, self.manager):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post("/api/staff/", self.payload()).status_code, 400)
        self.assertEqual(StaffModel.objects.count(), 1)

    def test_resend_login_details(self):
        self.client.force_authenticate(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            staff_id = self.client.post("/api/staff/", self.payload(), format="json").data["data"]["id"]
        first = emailed_password(mail.outbox[-1])
        url = f"/api/staff/{staff_id}/resend-login-details/"
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url)
        self.assertEqual(response.status_code, 200, response.data)
        second = emailed_password(mail.outbox[-1])
        user = StaffModel.objects.get(pk=staff_id).user
        user.refresh_from_db()
        self.assertNotEqual(first, second)
        self.assertTrue(user.check_password(second))
        self.assertFalse(user.check_password(first))

        user.must_change_password = False
        user.save()
        self.assertIn("Forgot password", str(self.client.post(url).data))
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(f"/api/staff/{self.create_staff(branch=self.unmanaged_branch).pk}/resend-login-details/").status_code, 404)
