"""
ASGI config for stokogen_restaurant_backend project: HTTP plus the ws/updates/ WebSocket.

Run it with an ASGI server, for example: daphne stokogen_restaurant_backend.asgi:application
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stokogen_restaurant_backend.settings")

# Django must be set up before the routing imports models.
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from realtime.auth import JWTQueryAuthMiddleware  # noqa: E402
from realtime.routing import websocket_urlpatterns  # noqa: E402

import utils.transport
application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # No origin check: sockets authenticate with a token, not cookies, and the frontend runs on other domains.
    "websocket": JWTQueryAuthMiddleware(URLRouter(websocket_urlpatterns)),
})
