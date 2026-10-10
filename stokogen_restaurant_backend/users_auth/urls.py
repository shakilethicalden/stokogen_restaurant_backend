from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    BusinessAdminRegisterView,
    BusinessViewSet,
    CouponViewSet,
    LoginView,
    MeView,
    PlanLimitViewSet,
    PlanViewSet,
    SubscriptionViewSet,
    SuperAdminRegisterView,
)

router = DefaultRouter()
router.register("plans", PlanViewSet, basename="plans")
router.register("plan-limits", PlanLimitViewSet, basename="plan-limits")
router.register("coupons", CouponViewSet, basename="coupons")
router.register("businesses", BusinessViewSet, basename="businesses")
router.register("subscriptions", SubscriptionViewSet, basename="subscriptions")

urlpatterns = [
    path("auth/register/super-admin/", SuperAdminRegisterView.as_view(), name="register-super-admin"),
    path("auth/register/business-admin/", BusinessAdminRegisterView.as_view(), name="register-business-admin"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/me/", MeView.as_view(), name="me"),
    path("", include(router.urls)),
]
