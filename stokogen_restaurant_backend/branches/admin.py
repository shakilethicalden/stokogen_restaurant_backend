from django.contrib import admin

from branches.models import BranchModel, TableModel, WarehouseModel


@admin.register(BranchModel)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "business", "phone_number", "branch_manager", "status", "created_at")
    list_filter = ("status", "business")
    search_fields = ("name", "business__name", "phone_number", "address")
    ordering = ("-created_at",)


@admin.register(TableModel)
class TableAdmin(admin.ModelAdmin):
    list_display = ("table_number", "branch", "capacity", "status", "table_location", "created_at")
    list_filter = ("status", "table_location", "branch__business", "branch")
    search_fields = ("table_number", "branch__name", "branch__business__name")
    ordering = ("-created_at",)


@admin.register(WarehouseModel)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "branch", "warehouse_incharge", "is_default_sale_warehouse", "status")
    list_filter = ("status", "is_default_sale_warehouse", "branch__business", "branch")
    search_fields = ("name", "branch__name", "warehouse_incharge__full_name")
