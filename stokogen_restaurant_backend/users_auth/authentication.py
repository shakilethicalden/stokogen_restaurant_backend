from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


# Endpoints a user with a temporary password can still call.
PASSWORD_CHANGE_ALLOWED_PATHS = (
    "/api/auth/me/",
    "/api/auth/change-password/",
    "/api/auth/logout/",
)


class PasswordChangeRequired(PermissionDenied):
    default_detail = "You must change your temporary password before using the API."
    default_code = "password_change_required"


class AccountJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        changed_at = user.password_changed_at
        if changed_at and token.get("iat", 0) < int(changed_at.timestamp()):
            raise InvalidToken("Token was issued before the last password change.")
        if user.must_change_password and request.path not in PASSWORD_CHANGE_ALLOWED_PATHS:
            raise PasswordChangeRequired()
        return result
