from django.urls import include, path
from rest_framework.routers import DefaultRouter

from order_management.views import CustomerViewSet, ReservationViewSet

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customers")
router.register("reservations", ReservationViewSet, basename="reservations")

urlpatterns = [
    path("", include(router.urls)),
]
