"""
Tests for the notification system: in-app records, FCM push, REST API, and admin.
"""

from unittest.mock import MagicMock, patch

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase, override_settings
from fcm_django.models import FCMDevice
from rest_framework import status
from rest_framework.test import APIClient

from api.notifications.admin import NotificationAdmin
from api.notifications.models import Notification
from api.notifications.services import (
    notify_user,
    send_push_notification,
    get_unread_notification_count,
)
from api.notifications.tasks import check_subscriptions_expiring
from api.support.models import SupportTicket

User = get_user_model()


class NotifyUserServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="employer_test@example.com_employer",
            email="employer_test@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )

    def test_notify_user_creates_in_app_notification(self):
        notification = notify_user(
            user=self.user,
            title="Test Title",
            body="Test body",
            notification_type=Notification.NotificationType.SYSTEM,
            send_push=False,
        )

        self.assertIsNotNone(notification)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(notification.user, self.user)
        self.assertEqual(notification.title, "Test Title")
        self.assertFalse(notification.is_read)

    def test_notify_user_skips_when_disabled(self):
        self.user.is_notification_enabled = False
        self.user.save(update_fields=["is_notification_enabled"])

        result = notify_user(
            user=self.user,
            title="Should not appear",
            body="Body",
            send_push=False,
        )

        self.assertIsNone(result)
        self.assertEqual(Notification.objects.count(), 0)

    @patch("api.notifications.services.messaging.send")
    def test_notify_user_sends_push_when_device_registered(self, mock_send):
        mock_send.return_value = "projects/test/messages/abc"
        FCMDevice.objects.create(
            user=self.user,
            registration_id="fake-fcm-token-123",
            type="android",
            active=True,
        )

        notification = notify_user(
            user=self.user,
            title="Push Test",
            body="Hello from test",
            send_push=True,
        )

        self.assertIsNotNone(notification)
        mock_send.assert_called_once()

    @patch("api.notifications.services.messaging.send")
    def test_send_push_notification_without_devices_returns_empty(self, mock_send):
        responses = send_push_notification(
            self.user,
            title="No devices",
            body="Should not call FCM",
        )

        self.assertEqual(responses, [])
        mock_send.assert_not_called()

    def test_unread_count_updates_after_create_and_read(self):
        notify_user(
            user=self.user,
            title="One",
            body="First",
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Two",
            body="Second",
            send_push=False,
        )
        self.assertEqual(get_unread_notification_count(self.user), 2)

        Notification.objects.filter(user=self.user).first().mark_as_read()
        self.assertEqual(get_unread_notification_count(self.user), 1)


class NotificationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="api_user@example.com_employer",
            email="api_user@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.other_user = User.objects.create_user(
            username="other@example.com_employer",
            email="other@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.client.force_authenticate(user=self.user)

        self.notification = notify_user(
            user=self.user,
            title="API Test",
            body="Visible to authenticated user",
            notification_type=Notification.NotificationType.SYSTEM,
            send_push=False,
        )
        notify_user(
            user=self.other_user,
            title="Private",
            body="Not visible",
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Review done",
            body="Completed review notification",
            notification_type=Notification.NotificationType.REVIEW_COMPLETED,
            send_push=False,
        )
        SupportTicket.objects.create(
            user=self.user,
            subject="Need help",
            category=SupportTicket.Category.NOTIFICATIONS,
            priority=SupportTicket.Priority.MEDIUM,
            description="Notification issue",
        )

    def test_list_returns_only_current_user_notifications(self):
        response = self.client.get("/api/notifications/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["data"]
        self.assertEqual(len(results), 2)
        self.assertEqual({item["title"] for item in results}, {"API Test", "Review done"})

    def test_unread_count_endpoint(self):
        response = self.client.get("/api/notifications/unread_count/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["data"]["unread_count"], 2)

    def test_mark_as_read(self):
        response = self.client.post(f"/api/notifications/{self.notification.id}/mark_as_read/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)

    @patch("api.notifications.views.send_badge_clear_notification")
    def test_mark_all_as_read(self, mock_badge_clear):
        response = self.client.post("/api/notifications/mark_all_as_read/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)
        mock_badge_clear.assert_called_once_with(self.user)

    def test_stats_endpoint(self):
        response = self.client.get("/api/notifications/stats/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total"], 2)
        self.assertEqual(response.data["unread_count"], 2)
        self.assertEqual(response.data["completed"], 1)
        self.assertEqual(response.data["support_tickets"], 1)


class NotificationAdminTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin_site = AdminSite()
        self.model_admin = NotificationAdmin(Notification, self.admin_site)
        self.staff_user = User.objects.create_superuser(
            username="admin@example.com_admin",
            email="admin@example.com",
            password="password123",
            role=User.Role.ADMIN,
        )
        self.target_user = User.objects.create_user(
            username="target@example.com_employer",
            email="target@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )

    def _build_admin_request(self):
        request = self.factory.post("/admin/notifications/notification/add/")
        request.user = self.staff_user
        request.session = "session"
        request._messages = FallbackStorage(request)
        return request

    @patch("api.notifications.admin.notify_user")
    def test_admin_create_calls_notify_user(self, mock_notify_user):
        FCMDevice.objects.create(
            user=self.target_user,
            registration_id="admin-test-token",
            type="android",
            active=True,
        )
        mock_notify_user.return_value = Notification(
            id=99,
            user=self.target_user,
            title="Admin Test",
            body="From admin",
        )
        request = self._build_admin_request()
        obj = Notification(
            user=self.target_user,
            title="Admin Test",
            body="From admin",
            notification_type=Notification.NotificationType.SYSTEM,
        )

        self.model_admin.save_model(request, obj, MagicMock(), change=False)

        mock_notify_user.assert_called_once()
        messages = list(get_messages(request))
        self.assertTrue(any(m.level_tag == "success" for m in messages))

    def test_admin_create_shows_error_when_notifications_disabled(self):
        self.target_user.is_notification_enabled = False
        self.target_user.save(update_fields=["is_notification_enabled"])

        request = self._build_admin_request()
        obj = Notification(
            user=self.target_user,
            title="Blocked",
            body="Should not save",
            notification_type=Notification.NotificationType.SYSTEM,
        )

        self.model_admin.save_model(request, obj, MagicMock(), change=False)

        self.assertEqual(Notification.objects.count(), 0)
        messages = list(get_messages(request))
        self.assertTrue(any("disabled" in str(m).lower() for m in messages))


class NotificationCeleryTaskTests(TestCase):
    fixtures = ["api/subscriptions/fixtures/subscription_plans.json"]

    def setUp(self):
        from api.companies.models import Company
        from api.subscriptions.models import SubscriptionPlan
        from django.utils import timezone
        from datetime import timedelta

        self.user = User.objects.create_user(
            username="celery_employer@example.com_employer",
            email="celery_employer@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name="Celery Co",
            registration_number="CELERY-001",
            business_email="celery_employer@example.com",
        )
        plan = SubscriptionPlan.objects.filter(is_active=True).exclude(plan_type="free").first()
        subscription = self.company.subscription
        subscription.plan = plan
        subscription.next_payment_date = timezone.now() + timedelta(days=3)
        subscription.save(update_fields=["plan", "next_payment_date"])

    @patch("api.notifications.tasks.notify_user")
    def test_check_subscriptions_expiring_creates_notification(self, mock_notify_user):
        result = check_subscriptions_expiring()

        mock_notify_user.assert_called_once()
        self.assertIn("completed", result.lower())
