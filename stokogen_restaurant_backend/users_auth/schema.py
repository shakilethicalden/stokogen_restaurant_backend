"""OpenAPI description of the project's JWT authentication, for drf-spectacular."""
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme


class AccountJWTScheme(SimpleJWTScheme):
    target_class = "users_auth.authentication.AccountJWTAuthentication"
