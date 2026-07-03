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
from api.companies.models import Company
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.disputes.models import Dispute
from api.reviews.models import PerformanceReview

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
        for item in results:
            self.assertIn("first_name", item)
            self.assertIn("last_name", item)
            self.assertIn("industry", item)
            self.assertIn("designation", item)

    def test_list_includes_employee_details_when_available(self):
        company = Company.objects.create(
            owner_user=self.user,
            company_name="Test Co",
            registration_number="REG12345",
            business_email="company@test.com",
        )
        employee_user = User.objects.create_user(
            username="employee@test.com_employee",
            email="employee@test.com",
            password="password123",
            role=User.Role.EMPLOYEE,
        )
        employee = EmployeeProfile.objects.create(
            user=employee_user,
            first_name="Jane",
            last_name="Doe",
            nin_number="NIN12345678",
            industry="Technology",
            designation="Software Engineer",
        )
        notify_user(
            user=self.user,
            title="Review Due",
            body="Performance review due",
            notification_type=Notification.NotificationType.REVIEW_DUE,
            ref_id=99,
            data={"employee_id": employee.id, "record_id": 99},
            send_push=False,
        )

        response = self.client.get("/api/notifications/")
        review_notification = next(
            item for item in response.data["data"] if item["title"] == "Review Due"
        )

        self.assertEqual(review_notification["first_name"], "Jane")
        self.assertEqual(review_notification["last_name"], "Doe")
        self.assertEqual(review_notification["industry"], "Technology")
        self.assertEqual(review_notification["designation"], "Software Engineer")

    def test_unread_count_endpoint(self):
        response = self.client.get("/api/notifications/unread_count/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["data"]["unread_count"], 2)

    def test_list_filters_by_notification_type_in(self):
        notify_user(
            user=self.user,
            title="Dispute raised",
            body="Dispute body",
            notification_type=Notification.NotificationType.DISPUTE_RAISED,
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Dispute resolved",
            body="Resolved body",
            notification_type=Notification.NotificationType.DISPUTE_RESOLVED,
            send_push=False,
        )

        response = self.client.get(
            "/api/notifications/",
            {
                "notification_type__in": (
                    "dispute_raised,dispute_responded,dispute_resolved"
                )
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["data"]
        returned_types = {item["notification_type"] for item in results}
        self.assertTrue(returned_types.issubset(
            {
                Notification.NotificationType.DISPUTE_RAISED,
                Notification.NotificationType.DISPUTE_RESPONDED,
                Notification.NotificationType.DISPUTE_RESOLVED,
            }
        ))
        self.assertIn(Notification.NotificationType.DISPUTE_RAISED, returned_types)
        self.assertIn(Notification.NotificationType.DISPUTE_RESOLVED, returned_types)
        self.assertNotIn(Notification.NotificationType.REVIEW_COMPLETED, returned_types)
        self.assertNotIn(Notification.NotificationType.REVIEW_DUE, returned_types)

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
        self.assertEqual(response.data["completed"]["review_completed"], 1)
        self.assertEqual(response.data["completed"]["total"], 1)
        self.assertEqual(response.data["support_tickets"], 1)

    def test_stats_groups_notification_types_by_category(self):
        notify_user(
            user=self.user,
            title="Dispute raised",
            body="A dispute was raised",
            notification_type=Notification.NotificationType.DISPUTE_RAISED,
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Dispute responded",
            body="A dispute was responded to",
            notification_type=Notification.NotificationType.DISPUTE_RESPONDED,
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Review pending",
            body="A review is pending",
            notification_type=Notification.NotificationType.REVIEW_PENDING,
            send_push=False,
        )
        notify_user(
            user=self.user,
            title="Subscription upgraded",
            body="Your plan was upgraded",
            notification_type=Notification.NotificationType.SUBSCRIPTION_UPGRADED,
            send_push=False,
        )

        response = self.client.get("/api/notifications/stats/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["disputes"]["dispute_raised"], 1)
        self.assertEqual(response.data["disputes"]["dispute_responded"], 1)
        self.assertEqual(response.data["disputes"]["dispute_resolved"], 0)
        self.assertEqual(response.data["disputes"]["total"], 2)
        self.assertEqual(response.data["reviews_due"]["review_pending"], 1)
        self.assertEqual(response.data["reviews_due"]["total"], 1)
        self.assertEqual(response.data["subscription_warnings"]["subscription_upgraded"], 1)
        self.assertEqual(response.data["subscription_warnings"]["total"], 1)


class NotificationEmployeeFieldsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.employer = User.objects.create_user(
            username="employer_fields@example.com_employer",
            email="employer_fields@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.employer,
            company_name="Fields Test Co",
            registration_number="FIELDS123",
            business_email="fields-co@example.com",
        )
        self.employee_user = User.objects.create_user(
            username="employee_fields@example.com_employee",
            email="employee_fields@example.com",
            password="password123",
            role=User.Role.EMPLOYEE,
        )
        self.employee = EmployeeProfile.objects.create(
            user=self.employee_user,
            first_name="Alice",
            last_name="Johnson",
            nin_number="NINFIELDS01",
            industry="Finance",
            designation="Analyst",
        )
        self.employment_record = EmploymentRecord.objects.create(
            employee=self.employee,
            company=self.company,
            designation="Senior Analyst",
            start_date="2024-01-01",
        )
        self.review = PerformanceReview.objects.create(
            employee=self.employee,
            company=self.company,
            employment_record=self.employment_record,
            title="Q1 Review",
            feedback_text="Strong performance",
            rating=4,
            reviewer=self.employer,
        )
        self.dispute = Dispute.objects.create(
            employee=self.employee,
            company=self.company,
            review=self.review,
            dispute_type=Dispute.DisputeType.REVIEW,
            title="Pay mismatch",
            reason="Salary does not match records",
        )
        self.client.force_authenticate(user=self.employer)

    def _get_notification_item(self, title):
        response = self.client.get("/api/notifications/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return next(item for item in response.data["data"] if item["title"] == title)

    def test_review_notification_resolves_employee_from_record_id(self):
        notify_user(
            user=self.employer,
            title="Review Due",
            body="Review due soon",
            notification_type=Notification.NotificationType.REVIEW_DUE,
            ref_id=self.employment_record.id,
            data={"record_id": self.employment_record.id},
            send_push=False,
        )

        item = self._get_notification_item("Review Due")
        self.assertEqual(item["first_name"], "Alice")
        self.assertEqual(item["last_name"], "Johnson")
        self.assertEqual(item["industry"], "Finance")
        self.assertEqual(item["designation"], "Senior Analyst")

    def test_dispute_notification_resolves_employee_from_dispute_ref(self):
        notify_user(
            user=self.employer,
            title="Dispute Resolved",
            body="Dispute resolved",
            notification_type=Notification.NotificationType.DISPUTE_RESOLVED,
            ref_id=self.dispute.id,
            data={"dispute_id": self.dispute.id},
            send_push=False,
        )

        item = self._get_notification_item("Dispute Resolved")
        self.assertEqual(item["first_name"], "Alice")
        self.assertEqual(item["last_name"], "Johnson")
        self.assertEqual(item["industry"], "Finance")
        self.assertEqual(item["designation"], "Senior Analyst")

    def test_stale_employee_id_falls_back_to_record_lookup(self):
        notify_user(
            user=self.employer,
            title="Stale Employee Id",
            body="Should still resolve employee",
            notification_type=Notification.NotificationType.REVIEW_OVERDUE,
            ref_id=self.employment_record.id,
            data={
                "employee_id": 999999,
                "record_id": self.employment_record.id,
            },
            send_push=False,
        )

        item = self._get_notification_item("Stale Employee Id")
        self.assertEqual(item["first_name"], "Alice")
        self.assertEqual(item["designation"], "Senior Analyst")

    def test_notify_user_persists_employee_snapshot_in_data(self):
        notification = notify_user(
            user=self.employer,
            title="Snapshot Test",
            body="Stores employee fields",
            notification_type=Notification.NotificationType.EMPLOYEE_ADDED,
            ref_id=self.employee.id,
            data={"employee_id": self.employee.id},
            send_push=False,
        )

        self.assertEqual(notification.data["first_name"], "Alice")
        self.assertEqual(notification.data["last_name"], "Johnson")
        self.assertEqual(notification.data["industry"], "Finance")
        self.assertEqual(notification.data["designation"], "Senior Analyst")

        item = self._get_notification_item("Snapshot Test")
        self.assertEqual(item["first_name"], "Alice")
        self.assertEqual(item["designation"], "Senior Analyst")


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
