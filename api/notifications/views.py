from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from api.core.mixin import GenericDotsViewSet, ListModelMixin
from api.core import helper
from .models import Notification
from .serializers import NotificationSerializer
from api.notifications.services import send_badge_clear_notification

class UserNotificationViewSets(GenericDotsViewSet, ListModelMixin):
    serializer_class = NotificationSerializer
    queryset = Notification.objects.all()
    permission_classes = [IsAuthenticated]
    search_fields = ["title"]

    def get_queryset(self):
        if self.request.user.is_anonymous:
            return super().get_queryset().none()
        else:
            queryset = self.queryset.filter(user=self.request.user).order_by('-created_at')
            self.queryset.filter(user=self.request.user, is_read=False).update(is_read=True)
        return queryset

    @action(detail=False, methods=["post"], url_path="mark-read", permission_classes=[IsAuthenticated])
    def mark_all_as_read(self, request):
        notifications = self.get_queryset().filter(is_read=False)
        updated_count = notifications.update(is_read=True)

        send_badge_clear_notification(request.user)

        return helper.SuccessResponse("All notification has been marked as read")

    @action(detail=False, methods=["get"], url_path="unread-count", permission_classes=[IsAuthenticated])
    def unread_notifications_count(self, request):
        unread_count = self.queryset.filter(user=self.request.user, is_read=False).count()
        return helper.SuccessResponse(data={"unread_count": unread_count})

