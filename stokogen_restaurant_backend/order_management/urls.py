from django.urls import include, path
from rest_framework.routers import DefaultRouter

from order_management.views import CustomerViewSet, LoyaltySettingsView, OrderViewSet, PaymentViewSet, ReservationViewSet

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customers")
router.register("reservations", ReservationViewSet, basename="reservations")
router.register("orders", OrderViewSet, basename="orders")
router.register("payments", PaymentViewSet, basename="payments")

urlpatterns = [
    path("loyalty-settings/", LoyaltySettingsView.as_view(), name="loyalty-settings"),
    path("", include(router.urls)),
]
