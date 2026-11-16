from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

from core.utils.timezones import adopt_client_time_zone

from users_auth.subscription_status import SUSPENDED, business_for_user, subscription_state


# Endpoints a user with a temporary password can still call.
PASSWORD_CHANGE_ALLOWED_PATHS = (
    "/api/auth/me/",
    "/api/auth/change-password/request-otp/",
    "/api/auth/change-password/verify-otp/",
    "/api/auth/change-password/",
    "/api/auth/logout/",
)


PASSWORD_STAMP_CLAIM = "pwd"
# Business-side billing (invoices, plan requests): open to expired businesses so they can renew.
BILLING_PATH_PREFIX = "/api/billing/"


def password_stamp(user):
    """Changes whenever the password changes; tokens carrying an older stamp are rejected."""
    changed_at = user.password_changed_at
    return int(changed_at.timestamp() * 1_000_000) if changed_at else 0


class PasswordChangeRequired(PermissionDenied):
    default_detail = "You must change your temporary password before using the API."
    default_code = "password_change_required"


class SubscriptionInactive(APIException):
    status_code = status.HTTP_402_PAYMENT_REQUIRED
    default_detail = "Your subscription has expired. Data is read-only until the subscription is renewed."
    default_code = "subscription_inactive"


class AccountJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        if token.get(PASSWORD_STAMP_CLAIM, 0) != password_stamp(user):
            raise InvalidToken("Token was issued before the last password change.")
        if user.must_change_password and request.path not in PASSWORD_CHANGE_ALLOWED_PATHS:
            raise PasswordChangeRequired()
        self.check_subscription(request, user)
        if user.role != user.Role.SUPER_ADMIN:
            adopt_client_time_zone(request, business_for_user(user))
        return result

    def check_subscription(self, request, user):
        """Expired or suspended businesses can read but not change data. Account endpoints stay open."""
        if request.method in SAFE_METHODS or request.path.startswith("/api/auth/"):
            return
        if user.role == user.Role.SUPER_ADMIN:
            return
        state = subscription_state(business_for_user(user))
        if not state["read_only"]:
            return
        if state["status"] == SUSPENDED:
            reason = f" Reason: {state['suspension_reason']}" if state["suspension_reason"] else ""
            raise SubscriptionInactive(f"This business is suspended. Data is read-only; contact support.{reason}")
        # An expired business must still be able to request and pay for a plan.
        if not request.path.startswith(BILLING_PATH_PREFIX):
            raise SubscriptionInactive()
