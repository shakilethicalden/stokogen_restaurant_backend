from django.urls import path

from reports.views import (
    DashboardReportView,
    InventoryReportView,
    PaymentsReportView,
    PurchasesReportView,
    SalesReportView,
    TopItemsReportView,
)

urlpatterns = [
    path("reports/dashboard/", DashboardReportView.as_view(), name="report-dashboard"),
    path("reports/sales/", SalesReportView.as_view(), name="report-sales"),
    path("reports/payments/", PaymentsReportView.as_view(), name="report-payments"),
    path("reports/top-items/", TopItemsReportView.as_view(), name="report-top-items"),
    path("reports/inventory/", InventoryReportView.as_view(), name="report-inventory"),
    path("reports/purchases/", PurchasesReportView.as_view(), name="report-purchases"),
]
