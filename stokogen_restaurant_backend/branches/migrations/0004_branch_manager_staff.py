import django.db.models.deletion
from django.db import migrations, models


def copy_managers(apps, schema_editor):
    Branch = apps.get_model("branches", "BranchModel")
    Staff = apps.get_model("employee_management", "StaffModel")
    alias = schema_editor.connection.alias
    for branch in Branch.objects.using(alias).exclude(branch_manager_id=None).iterator():
        staff = Staff.objects.using(alias).filter(
            user_id=branch.branch_manager_id, business_id=branch.business_id,
        ).first()
        if staff is None:
            raise RuntimeError(
                f"Branch {branch.pk} manager needs a linked StaffModel in the same business "
                "before applying branches.0004_branch_manager_staff."
            )
        Branch.objects.using(alias).filter(pk=branch.pk).update(branch_manager_staff_id=staff.pk)


def restore_managers(apps, schema_editor):
    Branch = apps.get_model("branches", "BranchModel")
    alias = schema_editor.connection.alias
    for branch in Branch.objects.using(alias).select_related("branch_manager_staff").iterator():
        user_id = branch.branch_manager_staff.user_id if branch.branch_manager_staff else None
        Branch.objects.using(alias).filter(pk=branch.pk).update(branch_manager_id=user_id)


class Migration(migrations.Migration):
    dependencies = [
        ("branches", "0003_warehousemodel_warehouse_incharge_and_more"),
        ("employee_management", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="branchmodel", name="branch_manager_staff",
            field=models.ForeignKey(
                to="employee_management.staffmodel", on_delete=django.db.models.deletion.SET_NULL,
                related_name="managed_branches", null=True, blank=True,
            ),
        ),
        migrations.RunPython(copy_managers, restore_managers),
        migrations.RemoveField(model_name="branchmodel", name="branch_manager"),
        migrations.RenameField(model_name="branchmodel", old_name="branch_manager_staff", new_name="branch_manager"),
    ]
