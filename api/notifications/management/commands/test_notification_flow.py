"""
Run a full notification flow check (in-app + optional FCM + broadcast).

Use in Docker to verify the stack end-to-end:

    python manage.py test_notification_flow --email target@example.com

    python manage.py test_notification_flow --email target@example.com --with-push

    python manage.py test_notification_flow --email target@example.com --with-broadcast
"""

from pathlib import Path

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.test.utils import override_settings
from fcm_django.models import FCMDevice
from firebase_admin import messaging
from rest_framework_simplejwt.tokens import RefreshToken

import firebase_admin

from api.broadcast.consumer import BroadcastConsumer
from api.notifications.models import Notification
from api.notifications.services import notify_user, send_push_notification, _stringify_fcm_data

User = get_user_model()

IN_MEMORY_CHANNEL_LAYERS = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
}


class Command(BaseCommand):
    help = "Verify notification and broadcast flows (for local/Docker debugging)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            required=True,
            help="Target user email to receive the test notification",
        )
        parser.add_argument(
            "--with-push",
            action="store_true",
            help="Also attempt a real FCM push (requires Firebase credentials + device token)",
        )
        parser.add_argument(
            "--with-broadcast",
            action="store_true",
            help="Also verify WebSocket broadcast delivery",
        )

    def handle(self, *args, **options):
        email = options["email"]
        user = User.objects.filter(email=email).first()
        if not user:
            self.stdout.write(self.style.ERROR(f"No user found with email: {email}"))
            return

        self.stdout.write(self.style.MIGRATE_HEADING("=== Notification flow test ==="))
        self._check_user_preferences(user)

        before_count = Notification.objects.filter(user=user).count()
        notification = notify_user(
            user=user,
            title="[Test] Notification flow check",
            body="If you see this in admin/API, in-app notifications work.",
            notification_type=Notification.NotificationType.SYSTEM,
            send_push=False,
        )

        if notification is None:
            self.stdout.write(
                self.style.ERROR("FAIL: notify_user returned None (notifications disabled?)")
            )
            return

        after_count = Notification.objects.filter(user=user).count()
        if after_count != before_count + 1:
            self.stdout.write(self.style.ERROR("FAIL: Notification row was not created in DB"))
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"PASS: Notification #{notification.id} created in database "
                f"(total for user: {after_count})"
            )
        )

        if options["with_push"]:
            self._test_push(user, notification)
        else:
            self.stdout.write(
                "INFO: Skipped FCM push (pass --with-push to test real Firebase delivery)"
            )

        if options["with_broadcast"]:
            self._test_broadcast(user)

        self.stdout.write(self.style.SUCCESS("\nDone. Check GET /api/notifications/ as the user."))

    def _check_user_preferences(self, user):
        self.stdout.write(f"User: {user.email} (id={user.id}, role={user.role})")
        if not user.is_notification_enabled:
            self.stdout.write(
                self.style.WARNING(
                    "WARN: is_notification_enabled=False — notifications will be skipped"
                )
            )
        else:
            self.stdout.write("User notifications: enabled")

    def _firebase_credentials_path(self):
        resolved = getattr(settings, "FIREBASE_CREDENTIALS_RESOLVED_PATH", None)
        if resolved:
            return Path(resolved)
        if settings.FIREBASE_CREDENTIALS_PATH:
            path = Path(settings.FIREBASE_CREDENTIALS_PATH)
            if not path.is_absolute():
                path = settings.BASE_DIR / path
            return path
        return settings.BASE_DIR / ".secrets"

    def _test_push(self, user, notification):
        self.stdout.write(self.style.MIGRATE_HEADING("=== FCM push test ==="))

        cred_path = self._firebase_credentials_path()
        if not cred_path.exists():
            self.stdout.write(
                self.style.ERROR(f"FAIL: Firebase credentials file not found at {cred_path}")
            )
            return

        if not firebase_admin._apps:
            self.stdout.write(
                self.style.ERROR(
                    "FAIL: Firebase Admin SDK is not initialized. "
                    f"Place a service-account JSON in {settings.BASE_DIR / '.secrets'} "
                    "or set FIREBASE_CREDENTIALS_PATH / FIREBASE_CREDENTIALS_JSON, then restart web."
                )
            )
            return

        self.stdout.write(self.style.SUCCESS(f"Firebase credentials: {cred_path}"))

        devices = FCMDevice.objects.filter(user=user, active=True)
        if not devices.exists():
            self.stdout.write(
                self.style.WARNING(
                    "WARN: No active FCM devices for this user. "
                    "Register via POST /api/notifications/user/devices/"
                )
            )
            return

        push_data = _stringify_fcm_data({
            **(notification.data or {}),
            "notification_id": notification.id,
            "notification_type": notification.notification_type,
            "ref_id": notification.ref_id or "",
            "is_priority": notification.is_priority,
            "title": notification.title,
            "body": notification.body,
        })

        sent = 0
        failed = 0
        for device in devices:
            token_preview = f"{device.registration_id[:24]}..." if device.registration_id else "(empty)"
            self.stdout.write(
                f"  Device #{device.id} ({device.type}, active={device.active}): {token_preview}"
            )
            try:
                message = messaging.Message(
                    notification=messaging.Notification(
                        title=notification.title,
                        body=notification.body,
                    ),
                    data=push_data,
                    token=device.registration_id,
                    android=messaging.AndroidConfig(
                        priority="high",
                        notification=messaging.AndroidNotification(
                            sound="default",
                            click_action="FLUTTER_NOTIFICATION_CLICK",
                        ),
                    ),
                )
                message_id = messaging.send(message)
                sent += 1
                self.stdout.write(self.style.SUCCESS(f"    -> SENT  message_id={message_id}"))
            except Exception as exc:
                failed += 1
                self.stdout.write(self.style.ERROR(f"    -> FAIL  {type(exc).__name__}: {exc}"))

        if sent and not failed:
            self.stdout.write(self.style.SUCCESS(f"PASS: FCM push delivered to {sent} device(s)"))
        elif sent:
            self.stdout.write(
                self.style.WARNING(f"PARTIAL: {sent} sent, {failed} failed (see errors above)")
            )
        else:
            self.stdout.write(self.style.ERROR(f"FAIL: All {failed} push attempt(s) failed"))

    @override_settings(CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS)
    def _test_broadcast(self, user):
        self.stdout.write(self.style.MIGRATE_HEADING("=== Broadcast WebSocket test ==="))

        # JWT creation must happen outside the async context (DB access).
        token = str(RefreshToken.for_user(user).access_token)

        async def _run(access_token):
            comm = WebsocketCommunicator(
                BroadcastConsumer.as_asgi(),
                f"/ws/broadcast/?token={access_token}",
            )
            connected, _ = await comm.connect()
            if not connected:
                return False, "WebSocket connection rejected (invalid token?)"

            channel_layer = get_channel_layer()
            await channel_layer.group_send(
                f"user_{user.id}",
                {
                    "type": "send_direct_message",
                    "sender_id": 0,
                    "sender": "Test Runner",
                    "sender_first_name": "Test",
                    "sender_last_name": "Runner",
                    "message": "Broadcast channel is working",
                    "datetime": "now",
                    "profile_picture": None,
                },
            )
            payload = await comm.receive_json_from()
            await comm.disconnect()
            return payload.get("message") == "Broadcast channel is working", payload

        try:
            ok, detail = async_to_sync(_run)(token)
            if ok:
                self.stdout.write(self.style.SUCCESS("PASS: Broadcast WebSocket delivery works"))
            else:
                self.stdout.write(self.style.ERROR(f"FAIL: Broadcast test failed — {detail}"))
        except Exception as exc:
            self.stdout.write(self.style.ERROR(f"FAIL: Broadcast test error — {exc}"))
