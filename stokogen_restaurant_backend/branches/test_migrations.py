from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class BranchManagerMigrationTests(TransactionTestCase):
    old_target = [("branches", "0003_warehousemodel_warehouse_incharge_and_more")]
    new_target = [("branches", "0004_branch_manager_staff")]

    def test_existing_manager_maps_to_staff_and_back(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.old_target)
        old_apps = executor.loader.project_state(self.old_target).apps
        User = old_apps.get_model("users_auth", "User")
        Business = old_apps.get_model("users_auth", "BusinessModel")
        Staff = old_apps.get_model("employee_management", "StaffModel")
        Branch = old_apps.get_model("branches", "BranchModel")
        user = User.objects.create(username="legacy-manager", role="MANAGER")
        business = Business.objects.create(name="Legacy")
        staff = Staff.objects.create(user=user, business=business, full_name="Manager", email="legacy@example.com",
                                     join_date="2026-10-11", role="MANAGER")
        branch = Branch.objects.create(business=business, branch_manager=user)
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(self.new_target)
            new_apps = executor.loader.project_state(self.new_target).apps
            self.assertEqual(new_apps.get_model("branches", "BranchModel").objects.get(pk=branch.pk).branch_manager_id, staff.pk)
            MigrationExecutor(connection).migrate(self.old_target)
            self.assertEqual(Branch.objects.get(pk=branch.pk).branch_manager_id, user.pk)
        finally:
            MigrationExecutor(connection).migrate(self.new_target)
