from django.contrib import admin

from branches.models import BranchModel, TableModel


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
