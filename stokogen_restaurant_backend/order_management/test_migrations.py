from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class OrderTablesMigrationTests(TransactionTestCase):
    def test_existing_single_table_order_is_preserved(self):
        previous = [("order_management", "0003_paymentmodel")]
        target = [("order_management", "0004_remove_order_table")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate(previous)
            apps = executor.loader.project_state(previous).apps
            business = apps.get_model("users_auth", "BusinessModel").objects.create(name="Legacy")
            branch = apps.get_model("branches", "BranchModel").objects.create(business=business, name="Main")
            table = apps.get_model("branches", "TableModel").objects.create(
                branch=branch, table_number="T1", capacity=4, status="OCCUPIED",
            )
            Order = apps.get_model("order_management", "OrderModel")
            order = Order.objects.create(branch=branch, table=table, order_number="ORD-LEGACY")
            takeaway = Order.objects.create(branch=branch, order_number="ORD-TAKEAWAY", order_type="TAKEAWAY")
            executor = MigrationExecutor(connection)
            executor.migrate(target)
            Order = executor.loader.project_state(target).apps.get_model("order_management", "OrderModel")
            migrated = Order.objects.get(pk=order.pk)
            self.assertNotIn("table", {field.name for field in Order._meta.get_fields()})
            self.assertEqual(list(migrated.tables.values_list("pk", flat=True)), [table.pk])
            self.assertFalse(Order.objects.get(pk=takeaway.pk).tables.exists())
        finally:
            MigrationExecutor(connection).migrate(latest)
