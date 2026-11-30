import logging

from firebase_admin import messaging
from fcm_django.models import FCMDevice

from api.notifications.models import Notification
from api.notifications.employee_context import enrich_notification_data

logger = logging.getLogger(__name__)


def _stringify_fcm_data(data):
    """FCM data payloads must only contain string values."""
    if not data:
        return {}
    return {str(key): "" if value is None else str(value) for key, value in data.items()}


def get_unread_notification_count(user):
    return Notification.objects.filter(user=user, is_read=False).count()


def send_push_notification(user, *, title, body, data=None, badge=None):
    if badge is None:
        badge = get_unread_notification_count(user)

    payload = _stringify_fcm_data(data)
    payload.setdefault("title", title)
    payload.setdefault("body", body)

    devices = FCMDevice.objects.filter(user=user, active=True)
    if not devices.exists():
        logger.debug("No active FCM devices for user %s", user.id)
        return []

    responses = []
    for device in devices:
        try:
            message = messaging.Message(
                notification=messaging.Notification(title=title, body=body),
                data=payload,
                token=device.registration_id,
                apns=messaging.APNSConfig(
                    payload=messaging.APNSPayload(
                        aps=messaging.Aps(badge=badge, sound="default")
                    )
                ),
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        sound="default",
                        click_action="FLUTTER_NOTIFICATION_CLICK",
                    ),
                ),
            )
            response = messaging.send(message)
            responses.append(response)
        except Exception:
            logger.exception(
                "FCM send failed for user %s on device %s",
                user.id,
                device.id,
            )
    return responses


def notify_user(
    user,
    *,
    title,
    body,
    notification_type=Notification.NotificationType.SYSTEM,
    ref_id=None,
    data=None,
    is_priority=False,
    send_push=True,
):
    """
    Save an in-app notification and optionally send it to registered FCM devices.
    """
    if getattr(user, "is_deleted", False):
        logger.debug("Skipping notification for closed account %s", user.id)
        return None

    if not getattr(user, "is_notification_enabled", True):
        logger.debug("Notifications disabled for user %s", user.id)
        return None

    notification_data = enrich_notification_data(
        notification_type,
        ref_id=ref_id,
        data=data,
    )
    notification = Notification.objects.create(
        user=user,
        title=title,
        body=body,
        notification_type=notification_type,
        is_priority=is_priority,
        ref_id=ref_id,
        data=notification_data,
    )

    if send_push:
        push_data = {
            **notification_data,
            "notification_id": notification.id,
            "notification_type": notification_type,
            "ref_id": ref_id or "",
            "is_priority": is_priority,
        }
        try:
            send_push_notification(
                user,
                title=title,
                body=body,
                data=push_data,
                badge=get_unread_notification_count(user),
            )
        except Exception:
            logger.exception("Push notification failed for user %s", user.id)

    return notification


def send_and_save_notification(user, title, message, ref_id, details):
    """Backward-compatible wrapper used by older notification call sites."""
    return notify_user(
        user,
        title=title,
        body=message,
        ref_id=ref_id,
        data=details or {},
    )


def send_badge_clear_notification(user):
    """Send a silent push to clear the app badge after notifications are read."""
    devices = FCMDevice.objects.filter(user=user, active=True)
    for device in devices:
        try:
            message = messaging.Message(
                token=device.registration_id,
                apns=messaging.APNSConfig(
                    payload=messaging.APNSPayload(
                        aps=messaging.Aps(badge=0, content_available=True)
                    )
                ),
                android=messaging.AndroidConfig(priority="high"),
                data={"action": "clear_badge"},
            )
            messaging.send(message)
        except Exception:
            logger.exception(
                "FCM badge clear failed for user %s on device %s",
                user.id,
                device.id,
            )
