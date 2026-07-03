from rest_framework import serializers

from api.notifications.employee_context import build_employee_lookup

from .models import Notification


class NotificationListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        notifications = list(data.all() if hasattr(data, "all") else data)
        employee_lookup = build_employee_lookup(notifications)
        return [
            NotificationSerializer(
                notification,
                context={**self.context, "employee_lookup": employee_lookup},
            ).to_representation(notification)
            for notification in notifications
        ]


class NotificationSerializer(serializers.ModelSerializer):
    """Serializer for notifications with all details"""
    notification_type_display = serializers.CharField(
        source="get_notification_type_display", read_only=True
    )
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    industry = serializers.SerializerMethodField()
    designation = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        list_serializer_class = NotificationListSerializer
        fields = [
            "id",
            "title",
            "body",
            "notification_type",
            "notification_type_display",
            "first_name",
            "last_name",
            "industry",
            "designation",
            "is_read",
            "data",
            "ref_id",
            "is_priority",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def _get_employee_context(self, obj):
        employee_lookup = self.context.get("employee_lookup")
        if employee_lookup is None:
            employee_lookup = build_employee_lookup([obj])
            self.context["employee_lookup"] = employee_lookup
        return employee_lookup.get(obj.id)

    def get_first_name(self, obj):
        context = self._get_employee_context(obj)
        return context.first_name if context else None

    def get_last_name(self, obj):
        context = self._get_employee_context(obj)
        return context.last_name if context else None

    def get_industry(self, obj):
        context = self._get_employee_context(obj)
        return context.industry if context else None

    def get_designation(self, obj):
        context = self._get_employee_context(obj)
        return context.designation if context else None


class NotificationStatsSerializer(serializers.Serializer):
    """Serializer for notification statistics"""
    total = serializers.IntegerField()
    unread_count = serializers.IntegerField()
    priority_notifications = serializers.IntegerField()
    support_tickets = serializers.IntegerField()
    disputes = serializers.DictField(child=serializers.IntegerField())
    reviews_due = serializers.DictField(child=serializers.IntegerField())
    reviews_overdue = serializers.DictField(child=serializers.IntegerField())
    completed = serializers.DictField(child=serializers.IntegerField())
    subscription_warnings = serializers.DictField(child=serializers.IntegerField())
    employees = serializers.DictField(child=serializers.IntegerField())
    admin = serializers.DictField(child=serializers.IntegerField())
