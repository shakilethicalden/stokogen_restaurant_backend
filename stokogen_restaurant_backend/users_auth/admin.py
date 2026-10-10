from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import BusinessModel, CouponModel, PlanLimitModel, PlanModel, SubscriptionModel, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("email", "username", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    ordering = ("email",)
    fieldsets = UserAdmin.fieldsets + (
        ("Role", {"fields": ("role",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Extra", {"fields": ("email", "role")}),
    )


@admin.register(PlanModel)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "billing_cycle", "price", "plan_order_id")
    list_filter = ("billing_cycle",)
    ordering = ("plan_order_id",)
    search_fields = ("name",)


@admin.register(PlanLimitModel)
class PlanLimitAdmin(admin.ModelAdmin):
    list_display = ("plan", "code", "label", "limit_value")
    list_filter = ("plan",)
    search_fields = ("plan__name", "code", "label")

@admin.register(CouponModel)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_type", "discount_value", "usage_limit", "used_count", "is_active", "valid_until")
    list_filter = ("discount_type", "is_active", "plans")
    search_fields = ("code", "description", "plans__name")
    filter_horizontal = ("plans",)


@admin.register(SubscriptionModel)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "coupon", "original_price", "discount_amount", "final_price", "start_date", "end_date", "is_active")
    list_filter = ("is_active", "plan", "coupon")
    search_fields = ("user__email", "plan__name", "coupon__code")


@admin.register(BusinessModel)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ("name", "contact_person", "email", "phone_number", "owner", "plan", "is_active")
    list_filter = ("is_active", "plan")
    search_fields = ("name", "contact_person", "email", "phone_number", "owner__email")
