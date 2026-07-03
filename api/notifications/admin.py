import logging

from django.contrib import admin, messages
from fcm_django.models import FCMDevice

from api.notifications.models import Notification
from api.notifications.employee_context import build_employee_lookup
from api.notifications.services import notify_user, send_push_notification

logger = logging.getLogger(__name__)


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "title",
        "notification_type",
        "is_read",
        "is_priority",
        "created_at",
    ]
    list_filter = ["is_read", "is_priority", "notification_type", "created_at"]
    search_fields = ["user__email", "user__username", "title", "body"]
    readonly_fields = ["created_at", "updated_at", "employee_details_preview"]
    ordering = ["-created_at"]
    actions = ["resend_push_notification"]

    fieldsets = (
        (
            "Basic Information",
            {
                "fields": (
                    "user",
                    "title",
                    "body",
                    "notification_type",
                    "is_priority",
                )
            },
        ),
        (
            "Additional Data",
            {
                "fields": ("data", "ref_id", "employee_details_preview"),
                "description": (
                    "For employee-linked notifications, set notification_type to "
                    "dispute_raised/review_due/etc. and provide ref_id (dispute id, "
                    "employment record id, or employee id). Employee fields are resolved "
                    "on save and returned by GET /api/notifications/."
                ),
            },
        ),
        (
            "Status",
            {
                "fields": ("is_read",),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return (
                *self.readonly_fields,
                "user",
                "title",
                "body",
                "notification_type",
                "is_priority",
                "ref_id",
                "data",
                "employee_details_preview",
            )
        return ("created_at", "updated_at", "employee_details_preview")

    @admin.display(description="Resolved employee fields (API)")
    def employee_details_preview(self, obj):
        if not obj or not obj.pk:
            return (
                "On create: set notification_type + ref_id (e.g. dispute id) so employee "
                "fields are auto-filled. System/subscription types have no employee."
            )

        context = build_employee_lookup([obj]).get(obj.pk)
        if not context or not context.has_values:
            return "No employee linked (expected for system/subscription notifications)."

        return (
            f"first_name={context.first_name}, last_name={context.last_name}, "
            f"industry={context.industry}, designation={context.designation}"
        )

    def save_model(self, request, obj, form, change):
        """
        Creating a notification from admin sends in-app + FCM push (test flow).
        Editing only updates read status / timestamps on existing rows.
        """
        if change:
            super().save_model(request, obj, form, change)
            return

        device_count = FCMDevice.objects.filter(user=obj.user, active=True).count()
        notification = notify_user(
            user=obj.user,
            title=obj.title,
            body=obj.body,
            notification_type=obj.notification_type,
            ref_id=obj.ref_id,
            data=obj.data or {},
            is_priority=obj.is_priority,
            send_push=True,
        )

        if notification is None:
            messages.error(
                request,
                f"No notification was created for {obj.user.email}. "
                "Notifications are disabled for this user (is_notification_enabled=False).",
            )
            return

        obj.pk = notification.pk
        obj.id = notification.id
        obj.data = notification.data
        obj.created_at = notification.created_at
        obj.updated_at = notification.updated_at

        context = build_employee_lookup([notification]).get(notification.id)
        if context and context.has_values:
            messages.info(
                request,
                f"Employee fields resolved: {context.first_name} {context.last_name} "
                f"({context.designation or 'no designation'}).",
            )
        elif obj.notification_type not in (
            Notification.NotificationType.SYSTEM,
            Notification.NotificationType.ADMIN_ACTION,
            Notification.NotificationType.SUBSCRIPTION_EXPIRING,
            Notification.NotificationType.SUBSCRIPTION_EXPIRED,
            Notification.NotificationType.SUBSCRIPTION_UPGRADED,
            Notification.NotificationType.SUBSCRIPTION_DOWNGRADED,
            Notification.NotificationType.SUBSCRIPTION_CANCELLED,
        ):
            messages.warning(
                request,
                "Employee fields are empty. Set ref_id to a valid dispute/record/employee id "
                "or include employee_id in data JSON.",
            )

        if device_count:
            messages.success(
                request,
                f"Notification #{notification.id} created and push sent to {obj.user.email} "
                f"({device_count} active device(s)).",
            )
        else:
            messages.warning(
                request,
                f"Notification #{notification.id} saved in-app for {obj.user.email}, "
                "but no active FCM device is registered — push was not delivered.",
            )

    @admin.action(description="Resend push to user's registered devices")
    def resend_push_notification(self, request, queryset):
        sent_count = 0
        no_device_count = 0

        for notification in queryset.select_related("user"):
            devices = FCMDevice.objects.filter(user=notification.user, active=True)
            if not devices.exists():
                no_device_count += 1
                continue

            push_data = {
                **(notification.data or {}),
                "notification_id": notification.id,
                "notification_type": notification.notification_type,
                "ref_id": notification.ref_id or "",
                "is_priority": notification.is_priority,
            }
            responses = send_push_notification(
                notification.user,
                title=notification.title,
                body=notification.body,
                data=push_data,
            )
            if responses:
                sent_count += 1

        if sent_count:
            self.message_user(
                request,
                f"Push resent for {sent_count} notification(s).",
                messages.SUCCESS,
            )
        if no_device_count:
            self.message_user(
                request,
                f"{no_device_count} notification(s) skipped — user has no active FCM device.",
                messages.WARNING,
            )
