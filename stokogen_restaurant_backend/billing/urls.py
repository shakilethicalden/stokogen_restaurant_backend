from django.urls import include, path
from rest_framework.routers import DefaultRouter

from billing.views import (AdminBusinessViewSet, AdminInvoiceViewSet, AnnouncementViewSet, AuditLogViewSet, CouponCheckView,
                           LiveAnnouncementView, MyInvoiceViewSet, OverviewView, PaymentInfoView, PaymentLedgerViewSet,
                           PlanRequestView, PlatformSettingsView, RevenueExportView, RevenueView, SuperAdminViewSet)

admin_router = DefaultRouter()
admin_router.register("invoices", AdminInvoiceViewSet, basename="admin-invoices")
admin_router.register("payments", PaymentLedgerViewSet, basename="admin-payments")
admin_router.register("businesses", AdminBusinessViewSet, basename="admin-businesses")
admin_router.register("announcements", AnnouncementViewSet, basename="admin-announcements")
admin_router.register("audit-logs", AuditLogViewSet, basename="admin-audit-logs")
admin_router.register("super-admins", SuperAdminViewSet, basename="admin-super-admins")

billing_router = DefaultRouter()
billing_router.register("invoices", MyInvoiceViewSet, basename="billing-invoices")

urlpatterns = [
    # Super admin
    path("admin/revenue/", RevenueView.as_view(), name="admin-revenue"),
    path("admin/revenue/export/", RevenueExportView.as_view(), name="admin-revenue-export"),
    path("admin/overview/", OverviewView.as_view(), name="admin-overview"),
    path("admin/settings/", PlatformSettingsView.as_view(), name="admin-settings"),
    path("admin/", include(admin_router.urls)),
    # Business admin
    path("billing/plan-requests/", PlanRequestView.as_view(), name="billing-plan-requests"),
    path("billing/payment-info/", PaymentInfoView.as_view(), name="billing-payment-info"),
    path("billing/coupons/validate/", CouponCheckView.as_view(), name="billing-coupon-check"),
    path("billing/", include(billing_router.urls)),
    # Everyone signed in
    path("announcements/", LiveAnnouncementView.as_view(), name="announcements"),
]
