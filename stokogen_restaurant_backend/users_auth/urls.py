from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    BusinessAdminRegisterView,
    BusinessViewSet,
    ChangePasswordOTPRequestView,
    ChangePasswordOTPVerifyView,
    ChangePasswordView,
    CouponViewSet,
    CurrencyListView,
    LoginView,
    LogoutView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetOTPVerifyView,
    PasswordResetRequestView,
    TimeZoneListView,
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
    path("time-zones/", TimeZoneListView.as_view(), name="time-zones"),
    path("currencies/", CurrencyListView.as_view(), name="currencies"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/change-password/request-otp/", ChangePasswordOTPRequestView.as_view(), name="change-password-request-otp"),
    path("auth/change-password/verify-otp/", ChangePasswordOTPVerifyView.as_view(), name="change-password-verify-otp"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("auth/password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("auth/password-reset/verify-otp/", PasswordResetOTPVerifyView.as_view(), name="password-reset-verify-otp"),
    path("auth/password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("", include(router.urls)),
]
