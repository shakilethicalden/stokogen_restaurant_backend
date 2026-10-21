"""JWT authentication for WebSockets. Browsers cannot set headers on a WebSocket, so the access token
comes in the query string: ws://host/ws/updates/?token=<access token>."""
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from users_auth.authentication import PASSWORD_STAMP_CLAIM, AccountJWTAuthentication, password_stamp


@database_sync_to_async
def user_for_token(raw_token):
    """The same checks as the REST API, except that read-only subscriptions may still listen."""
    auth = AccountJWTAuthentication()
    try:
        token = auth.get_validated_token(raw_token)
        user = auth.get_user(token)
    except (AuthenticationFailed, InvalidToken, TokenError):
        return AnonymousUser()
    if not user.is_active or user.must_change_password or token.get(PASSWORD_STAMP_CLAIM, 0) != password_stamp(user):
        return AnonymousUser()
    return user


class JWTQueryAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        query = parse_qs(scope.get("query_string", b"").decode())
        token = (query.get("token") or [""])[0]
        scope = {**scope, "user": await user_for_token(token) if token else AnonymousUser()}
        return await self.app(scope, receive, send)
