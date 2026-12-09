"""
ASGI config for vettamhr project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vettamhr.settings')

# get_asgi_application() calls django.setup(), which must happen before any
# Django model or app imports (e.g. consumers, routing).
from django.core.asgi import get_asgi_application
django_asgi_app = get_asgi_application()

# Only import routing AFTER django.setup() has run above.
from channels.routing import ProtocolTypeRouter, URLRouter
from api.core.ws_middleware import JWTAuthMiddleware
from api.chat.routing import websocket_urlpatterns as chat_ws
from api.broadcast.routing import websocket_urlpatterns as broadcast_ws
from api.disputes.routing import websocket_urlpatterns as disputes_ws

import utils.transport
import utils.session
application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": JWTAuthMiddleware(
        URLRouter(
            chat_ws + broadcast_ws + disputes_ws
        )
    ),
})
