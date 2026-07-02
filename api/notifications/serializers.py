from rest_framework import serializers
from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    """Serializer for notifications with all details"""
    notification_type_display = serializers.CharField(source='get_notification_type_display', read_only=True)
    
    class Meta:
        model = Notification
        fields = [
            'id', 'title', 'body', 'notification_type', 'notification_type_display',
            'is_read', 'data', 'ref_id', 'is_priority',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class NotificationStatsSerializer(serializers.Serializer):
    """Serializer for notification statistics"""
    total = serializers.IntegerField()
    unread_count = serializers.IntegerField()
    disputes = serializers.IntegerField()
    reviews_due = serializers.IntegerField()
    reviews_overdue = serializers.IntegerField()
    completed = serializers.IntegerField()
    support_tickets = serializers.IntegerField()
    subscription_warnings = serializers.IntegerField()
    priority_notifications = serializers.IntegerField()
