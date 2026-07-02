from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status, filters
from django_filters.rest_framework import DjangoFilterBackend

from api.core.mixin import GenericDotsViewSet, ListModelMixin
from api.core import helper
from .models import Notification
from .serializers import NotificationSerializer, NotificationStatsSerializer
from api.notifications.services import send_badge_clear_notification
from api.support.models import SupportTicket


class UserNotificationViewSets(GenericDotsViewSet, ListModelMixin):
    """
    Comprehensive notification management with filtering.
    
    Query Parameters:
    - is_read: true/false (filter by read status)
    - notification_type: dispute_raised, review_due, subscription_expiring, etc.
    - is_priority: true/false (filter by priority)
    - search: search in title and body
    - ordering: -created_at (default), created_at, -updated_at
    
    Examples:
    - GET /api/notifications/?is_read=false (unread only)
    - GET /api/notifications/?notification_type=review_overdue (reviews overdue)
    - GET /api/notifications/?is_read=false&notification_type=dispute_raised (unread disputes)
    - GET /api/notifications/?is_priority=true (priority only)
    - GET /api/notifications/?search=dispute (search)
    """
    serializer_class = NotificationSerializer
    queryset = Notification.objects.all()
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_read', 'notification_type', 'is_priority']
    search_fields = ['title', 'body']
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        """Get notifications for current user only"""
        if self.request.user.is_anonymous:
            return super().get_queryset().none()
        else:
            return self.queryset.filter(user=self.request.user)
    
    # ========== Action Endpoints ==========
    
    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def mark_all_as_read(self, request):
        """Mark all unread notifications as read"""
        notifications = self.get_queryset().filter(is_read=False)
        updated_count = notifications.update(is_read=True)
        
        send_badge_clear_notification(request.user)
        
        return helper.SuccessResponse(f"{updated_count} notifications marked as read")
    
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated])
    def mark_as_read(self, request, pk=None):
        """Mark single notification as read"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user:
            return Response(
                {'error': 'Permission denied'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.mark_as_read()
        serializer = self.get_serializer(notification)
        return Response(serializer.data)
    
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated])
    def mark_as_unread(self, request, pk=None):
        """Mark single notification as unread"""
        notification = self.get_object()
        
        # Check permission
        if notification.user != request.user:
            return Response(
                {'error': 'Permission denied'},
                status=status.HTTP_403_FORBIDDEN
            )
        
        notification.mark_as_unread()
        serializer = self.get_serializer(notification)
        return Response(serializer.data)
    
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def unread_count(self, request):
        """Get unread notification count"""
        unread_count = self.get_queryset().filter(is_read=False).count()
        return helper.SuccessResponse(data={"unread_count": unread_count})
    
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def stats(self, request):
        """Get notification statistics"""
        queryset = self.get_queryset()
        
        stats_data = {
            'total': queryset.count(),
            'unread_count': queryset.filter(is_read=False).count(),
            'disputes': queryset.filter(
                notification_type__in=[
                    Notification.NotificationType.DISPUTE_RAISED,
                    Notification.NotificationType.DISPUTE_RESPONDED,
                    Notification.NotificationType.DISPUTE_RESOLVED,
                ]
            ).count(),
            'reviews_due': queryset.filter(
                notification_type=Notification.NotificationType.REVIEW_DUE
            ).count(),
            'reviews_overdue': queryset.filter(
                notification_type=Notification.NotificationType.REVIEW_OVERDUE
            ).count(),
            'completed': queryset.filter(
                notification_type=Notification.NotificationType.REVIEW_COMPLETED
            ).count(),
            'support_tickets': SupportTicket.objects.filter(user=request.user).count(),
            'subscription_warnings': queryset.filter(
                notification_type__in=[
                    Notification.NotificationType.SUBSCRIPTION_EXPIRING,
                    Notification.NotificationType.SUBSCRIPTION_EXPIRED,
                ]
            ).count(),
            'priority_notifications': queryset.filter(is_priority=True).count(),
        }
        
        serializer = NotificationStatsSerializer(stats_data)
        return Response(serializer.data)
