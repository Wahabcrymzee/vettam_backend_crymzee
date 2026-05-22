from django.urls import path
from api.chat.views import ChatMessageViewSet, ChatHistoryView

urlpatterns = [
    path("", ChatMessageViewSet.as_view({"get": "list"}), name="recent-chats"),
    path("history/", ChatHistoryView.as_view({"get": "list"}), name="chat-history"),
]
