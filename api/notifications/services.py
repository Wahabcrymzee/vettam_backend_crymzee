from firebase_admin import messaging
from api.notifications.models import  Notification
from fcm_django.models import FCMDevice


def send_notification(device_id, title, message, details, badge=1):
    notification = messaging.Notification(title=title, body=message)
    apns_config = messaging.APNSConfig(payload=messaging.APNSPayload(messaging.Aps(badge=badge)))
    message = messaging.Message(notification=notification, data=details, token=device_id, apns=apns_config)
    response = messaging.send(message)
    return response


def get_unread_notification_count(user):
    """
    Calculates the number of unread notifications for a given user.
    """
    return Notification.objects.filter(user=user, is_read=False).count()

def send_and_save_notification(user, title, message, ref_id, details):
    # Check if user has notifications enabled
    if not user.is_notification_enabled:
        print(f"Notifications disabled for user {user.id}. Skipping notification.")
        return

    try:
        Notification.objects.create(
            title=title,
            body=message,
            user=user,
            ref_id=ref_id,
            data=details
        )
    except Exception as e:
        print(f"Failed to save notification for user {user.id}: {e}")

    try:
        # Calculate current unread count AFTER saving the new notification
        badge = get_unread_notification_count(user)
        print(f"Sending notification to user {user.id} with title '{title}' and message '{message}'")
        print(f"Ref ID: {ref_id}")
        print(f"Details: {details}")
        print(f"User {user.id} has notifications enabled.")
        print(f"Total unread notifications for user {user.id}: {badge}")
        print(f"Preparing to send FCM notification to user {user.id}")
        print(f"Calculated badge count {badge} for user {user.id}")
        devices = FCMDevice.objects.filter(user=user, active=True)
        for device in devices:
            try:
                print(f"details: {details}")
                print(f"in Try of sending FCM to user {user.id} on device {device.id}")
                send_notification(device.registration_id, title, message, details, badge)
            except Exception as e:
                print(f"FCM send failed for user {user.id} on device {device.id}: {e}")
    except Exception as e:
        print(f"Device fetching or sending failed for user {user.id}: {e}")

def send_badge_clear_notification(user):
    """
    Sends a silent FCM notification to clear the badge count for a user's devices.
    """
    try:
        devices = FCMDevice.objects.filter(user=user, active=True)
        for device in devices:
            try:
                # Send a silent notification with badge: 0
                message = messaging.Message(
                    token=device.registration_id,
                    apns=messaging.APNSConfig(payload=messaging.APNSPayload(messaging.Aps(badge=0, content_available=True))),
                    data={'action': 'clear_badge'} 
                )
                messaging.send(message)
                print(f"FCM badge clear sent for user {user.id} on device {device.id}")
            except Exception as e:
                print(f"FCM badge clear failed for user {user.id} on device {device.id}: {e}")
    except Exception as e:
        print(f"Device fetching or badge clearing failed for user {user.id}: {e}")