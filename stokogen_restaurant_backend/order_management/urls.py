from django.urls import include, path
from rest_framework.routers import DefaultRouter

from order_management.views import (CustomerViewSet, LoyaltySettingsView, OrderViewSet, PaymentViewSet,
                                    PublicOrderInvoiceView, ReservationViewSet)

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customers")
router.register("reservations", ReservationViewSet, basename="reservations")
router.register("orders", OrderViewSet, basename="orders")
router.register("payments", PaymentViewSet, basename="payments")

urlpatterns = [
    path("loyalty-settings/", LoyaltySettingsView.as_view(), name="loyalty-settings"),
    path("public/orders/<str:share_token>/", PublicOrderInvoiceView.as_view(), name="public-order-invoice"),
    path("", include(router.urls)),
]
