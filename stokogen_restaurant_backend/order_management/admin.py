from django.contrib import admin

from order_management.models import (
    CustomerModel,
    OrderItemAddonModel,
    OrderItemModel,
    OrderItemModifierModel,
    OrderModel,
    PaymentModel,
    ReservationModel,
)


@admin.register(CustomerModel)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("full_name", "branch", "email", "phone", "loyalty_points", "created_at")
    list_filter = ("branch", "created_at")
    search_fields = ("full_name", "email", "phone", "address", "branch__name")


@admin.register(ReservationModel)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("customer", "branch", "reservation_date", "reservation_time", "number_of_guests", "status", "source")
    list_filter = ("status", "source", "reservation_date", "branch")
    search_fields = ("customer__full_name", "customer__email", "customer__phone", "branch__name", "note")
    filter_horizontal = ("tables",)


class OrderItemAddonInline(admin.TabularInline):
    model = OrderItemAddonModel
    extra = 0
    readonly_fields = ("name", "price")


class OrderItemModifierInline(admin.TabularInline):
    model = OrderItemModifierModel
    extra = 0
    readonly_fields = ("group_name", "name", "extra_price")


class OrderItemInline(admin.TabularInline):
    model = OrderItemModel
    extra = 0
    readonly_fields = ("item_name", "unit_price", "total_price")


@admin.register(OrderModel)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "branch", "customer", "order_by", "order_type", "payment_status", "subtotal", "paid_amount", "created_at")
    list_filter = ("order_type", "payment_status", "branch", "created_at")
    search_fields = ("order_number", "customer__full_name", "customer__phone", "tables__table_number", "order_by__email", "notes")
    readonly_fields = ("order_number", "subtotal", "paid_amount", "payment_status")
    inlines = (OrderItemInline,)
    filter_horizontal = ("tables",)


@admin.register(OrderItemModel)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "item_name", "quantity", "unit_price", "total_price", "kitchen_status")
    list_filter = ("kitchen_status",)
    search_fields = ("order__order_number", "item_name", "note")
    inlines = (OrderItemAddonInline, OrderItemModifierInline)


@admin.register(PaymentModel)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "amount", "payment_method", "status", "received_by", "created_at")
    list_filter = ("payment_method", "status", "order__branch")
    search_fields = ("order__order_number", "transaction_reference")
    readonly_fields = tuple(field.name for field in PaymentModel._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
