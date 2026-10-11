from django.contrib import admin

from order_management.models import CustomerModel, ReservationModel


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
