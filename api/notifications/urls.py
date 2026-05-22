from django.urls import path
from api.notifications.views import UserNotificationViewSets

urlpatterns = [
    path("", UserNotificationViewSets.as_view({"get": "list"}), name="notifications-list"),
    path("mark-read/", UserNotificationViewSets.as_view({"post": "mark_all_as_read"}), name="notifications-mark-read"),
    path("unread-count/", UserNotificationViewSets.as_view({"get": "unread_notifications_count"}), name="notifications-unread-count"),
]
