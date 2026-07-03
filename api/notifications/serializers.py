from rest_framework import serializers

from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord

from .models import Notification

EMPLOYEE_REF_NOTIFICATION_TYPES = {
    Notification.NotificationType.EMPLOYEE_ADDED,
    Notification.NotificationType.EMPLOYEE_REMOVED,
    Notification.NotificationType.EMPLOYEE_HISTORY_UPDATED,
}

REVIEW_NOTIFICATION_TYPES = {
    Notification.NotificationType.REVIEW_DUE,
    Notification.NotificationType.REVIEW_PENDING,
    Notification.NotificationType.REVIEW_COMPLETED,
    Notification.NotificationType.REVIEW_OVERDUE,
}

DISPUTE_NOTIFICATION_TYPES = {
    Notification.NotificationType.DISPUTE_RAISED,
    Notification.NotificationType.DISPUTE_RESPONDED,
    Notification.NotificationType.DISPUTE_RESOLVED,
}


def build_employee_lookup(notifications):
    """Map notification IDs to related employee profiles for list responses."""
    employee_ids = set()
    record_ids = set()
    dispute_ids = set()
    direct_employee_refs = {}
    record_refs = {}
    dispute_refs = {}

    for notification in notifications:
        data = notification.data or {}
        employee_id = data.get("employee_id")
        if employee_id is not None:
            employee_id = int(employee_id)
            direct_employee_refs[notification.id] = employee_id
            employee_ids.add(employee_id)
            continue

        if notification.notification_type in EMPLOYEE_REF_NOTIFICATION_TYPES and notification.ref_id:
            direct_employee_refs[notification.id] = notification.ref_id
            employee_ids.add(notification.ref_id)
        elif notification.notification_type in REVIEW_NOTIFICATION_TYPES and notification.ref_id:
            record_refs[notification.id] = notification.ref_id
            record_ids.add(notification.ref_id)
        elif notification.notification_type in DISPUTE_NOTIFICATION_TYPES and notification.ref_id:
            dispute_refs[notification.id] = notification.ref_id
            dispute_ids.add(notification.ref_id)

    employees_by_id = EmployeeProfile.objects.in_bulk(employee_ids) if employee_ids else {}

    records_by_id = {}
    if record_ids:
        records_by_id = EmploymentRecord.objects.filter(
            id__in=record_ids
        ).select_related("employee").in_bulk()

    disputes_by_id = {}
    if dispute_ids:
        disputes_by_id = Dispute.objects.filter(
            id__in=dispute_ids
        ).select_related("employee").in_bulk()

    lookup = {}
    for notification in notifications:
        if notification.id in direct_employee_refs:
            lookup[notification.id] = employees_by_id.get(direct_employee_refs[notification.id])
        elif notification.id in record_refs:
            record = records_by_id.get(record_refs[notification.id])
            lookup[notification.id] = record.employee if record else None
        elif notification.id in dispute_refs:
            dispute = disputes_by_id.get(dispute_refs[notification.id])
            lookup[notification.id] = dispute.employee if dispute else None
        else:
            lookup[notification.id] = None

    return lookup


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

    def _get_employee(self, obj):
        employee_lookup = self.context.get("employee_lookup")
        if employee_lookup is None:
            employee_lookup = build_employee_lookup([obj])
            self.context["employee_lookup"] = employee_lookup
        return employee_lookup.get(obj.id)

    def get_first_name(self, obj):
        employee = self._get_employee(obj)
        return employee.first_name if employee else None

    def get_last_name(self, obj):
        employee = self._get_employee(obj)
        return employee.last_name if employee else None

    def get_industry(self, obj):
        employee = self._get_employee(obj)
        return employee.industry if employee else None

    def get_designation(self, obj):
        employee = self._get_employee(obj)
        return employee.designation if employee else None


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
