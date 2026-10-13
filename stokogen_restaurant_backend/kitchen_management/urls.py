from django.urls import include, path
from rest_framework.routers import DefaultRouter

from kitchen_management.views import (
    KitchenDashboardViewSet,
    KitchenTicketItemViewSet,
    KitchenTicketViewSet,
)

router = DefaultRouter()
router.register("kitchen-tickets", KitchenTicketViewSet, basename="kitchen-tickets")
router.register("kitchen-ticket-items", KitchenTicketItemViewSet, basename="kitchen-ticket-items")
router.register("kitchen-dashboard", KitchenDashboardViewSet, basename="kitchen-dashboard")

urlpatterns = [
    path("", include(router.urls)),
]
