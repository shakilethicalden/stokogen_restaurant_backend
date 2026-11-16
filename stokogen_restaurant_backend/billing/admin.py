from django.contrib import admin

from billing.models import Announcement, AuditLog, Invoice, InvoicePayment, PlatformSettings


class InvoicePaymentInline(admin.TabularInline):
    model = InvoicePayment
    extra = 0
    readonly_fields = ("kind", "amount", "method", "reference", "paid_at", "recorded_by", "created_at")
    can_delete = False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "business", "plan", "kind", "status", "total_amount", "amount_paid", "due_date", "issued_at")
    list_filter = ("status", "kind")
    search_fields = ("number", "business__name")
    readonly_fields = ("amount_paid", "amount_refunded")
    inlines = (InvoicePaymentInline,)


@admin.register(InvoicePayment)
class InvoicePaymentAdmin(admin.ModelAdmin):
    list_display = ("invoice", "kind", "amount", "method", "reference", "paid_at")
    list_filter = ("kind", "method")
    search_fields = ("invoice__number", "reference")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "summary", "actor_email", "business")
    list_filter = ("action",)
    search_fields = ("summary", "actor_email")


admin.site.register(Announcement)
admin.site.register(PlatformSettings)
