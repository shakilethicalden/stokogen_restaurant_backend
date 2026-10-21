from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


# Endpoints a user with a temporary password can still call.
PASSWORD_CHANGE_ALLOWED_PATHS = (
    "/api/auth/me/",
    "/api/auth/change-password/request-otp/",
    "/api/auth/change-password/verify-otp/",
    "/api/auth/change-password/",
    "/api/auth/logout/",
)


PASSWORD_STAMP_CLAIM = "pwd"


def password_stamp(user):
    """Changes whenever the password changes; tokens carrying an older stamp are rejected."""
    changed_at = user.password_changed_at
    return int(changed_at.timestamp() * 1_000_000) if changed_at else 0


class PasswordChangeRequired(PermissionDenied):
    default_detail = "You must change your temporary password before using the API."
    default_code = "password_change_required"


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
        return result
