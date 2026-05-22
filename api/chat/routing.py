from django.urls import re_path
from api.chat.consumers import Chat

websocket_urlpatterns = [
    re_path(r"^ws/chat/(?P<id>\d+)/$", Chat.as_asgi()),
]
