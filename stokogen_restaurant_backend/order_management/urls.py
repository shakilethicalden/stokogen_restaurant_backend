from django.urls import include, path
from rest_framework.routers import DefaultRouter

from order_management.views import CustomerViewSet, OrderViewSet, ReservationViewSet

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customers")
router.register("reservations", ReservationViewSet, basename="reservations")
router.register("orders", OrderViewSet, basename="orders")

urlpatterns = [
    path("", include(router.urls)),
]
