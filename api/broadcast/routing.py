from django.urls import re_path
from api.broadcast.consumer import BroadcastConsumer

websocket_urlpatterns = [
    re_path(r"^ws/broadcast/$", BroadcastConsumer.as_asgi()),
]
