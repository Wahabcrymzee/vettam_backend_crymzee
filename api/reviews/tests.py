from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from api.companies.models import Company
from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.notifications.models import Notification
from api.reviews.models import PerformanceReview

User = get_user_model()


class RaiseDisputeAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.employer = User.objects.create_user(
            username="employer_dispute@example.com_employer",
            email="employer_dispute@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.employer,
            company_name="Dispute Test Co",
            registration_number="DISP123",
            business_email="dispute-co@example.com",
        )
        self.employee_user = User.objects.create_user(
            username="employee_dispute@example.com_employee",
            email="employee_dispute@example.com",
            password="password123",
            role=User.Role.EMPLOYEE,
        )
        self.employee = EmployeeProfile.objects.create(
            user=self.employee_user,
            first_name="Sam",
            last_name="Taylor",
            nin_number="NINDISP001",
            industry="Healthcare",
            designation="Nurse",
        )
        self.employment_record = EmploymentRecord.objects.create(
            employee=self.employee,
            company=self.company,
            designation="Senior Nurse",
            start_date="2024-01-01",
        )
        self.review = PerformanceReview.objects.create(
            employee=self.employee,
            company=self.company,
            employment_record=self.employment_record,
            title="Annual Review",
            feedback_text="Good work overall",
            rating=4,
            reviewer=self.employer,
        )
        self.client.force_authenticate(user=self.employee_user)

    def test_raise_dispute_creates_notification_for_employer(self):
        response = self.client.post(
            f"/api/employee/reviews/{self.review.id}/dispute/",
            {"reason": "The rating does not reflect my performance."},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(Dispute.objects.filter(review=self.review).exists())

        notification = Notification.objects.get(
            user=self.employer,
            notification_type=Notification.NotificationType.DISPUTE_RAISED,
        )
        self.assertIn("Review Dispute", notification.title)
        self.assertEqual(notification.data["employee_id"], self.employee.id)
        self.assertEqual(notification.data["first_name"], "Sam")
        self.assertEqual(notification.data["designation"], "Senior Nurse")
