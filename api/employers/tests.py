from datetime import date

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from api.companies.models import Company
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.subscriptions.models import CompanySubscription, SubscriptionPlan

User = get_user_model()


class EmployerEmployeeEmploymentHistoryApiTestCase(APITestCase):
    def setUp(self):
        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Plan",
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Basic plan",
            features=["basic_profiles", "email_support", "mobile_app_access"],
            max_employees=10,
            price=5000,
            paystack_plan_code="PLN_basic_monthly_employer_hist",
            is_active=True,
        )

        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "Employment history tracking",
                "Performance reviews",
                "Dispute management",
                "Chat communication",
                "Mobile app access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_employer_hist",
            is_active=True,
        )

        self.basic_employer = User.objects.create_user(
            username="basic_employer_history",
            email="basic_employer_history@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        self.pro_employer = User.objects.create_user(
            username="pro_employer_history",
            email="pro_employer_history@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )

        self.basic_company = Company.objects.create(
            company_name="Basic Employer Company",
            registration_number="BASICHIST001",
            business_email="basic.history@company.com",
            owner_user=self.basic_employer,
            country="NG",
            state="Lagos",
        )
        self.pro_company = Company.objects.create(
            company_name="Pro Employer Company",
            registration_number="PROHIST001",
            business_email="pro.history@company.com",
            owner_user=self.pro_employer,
            country="NG",
            state="Lagos",
        )

        CompanySubscription.objects.create(
            company=self.basic_company,
            plan=self.basic_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        CompanySubscription.objects.create(
            company=self.pro_company,
            plan=self.professional_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )

        self.shared_employee_user = User.objects.create_user(
            username="shared_employee_history",
            email="shared_employee_history@test.com",
            password="testpass123",
            role=User.Role.EMPLOYEE,
        )
        self.shared_employee = EmployeeProfile.objects.create(
            user=self.shared_employee_user,
            first_name="Shared",
            last_name="Employee",
            nin_number="91919191919",
        )

        self.other_employee_user = User.objects.create_user(
            username="other_employee_history",
            email="other_employee_history@test.com",
            password="testpass123",
            role=User.Role.EMPLOYEE,
        )
        self.other_employee = EmployeeProfile.objects.create(
            user=self.other_employee_user,
            first_name="Other",
            last_name="Employee",
            nin_number="92929292929",
        )

        self.previous_record = EmploymentRecord.objects.create(
            employee=self.shared_employee,
            company=self.basic_company,
            department="Sales",
            designation="Sales Executive",
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
            status=EmploymentRecord.Status.RESIGNED,
            offboard_review="Completed contract successfully.",
        )

        self.current_record = EmploymentRecord.objects.create(
            employee=self.shared_employee,
            company=self.pro_company,
            department="Engineering",
            designation="Backend Developer",
            start_date=date(2024, 1, 1),
            status=EmploymentRecord.Status.ACTIVE,
            onboarded_by=self.pro_employer,
        )

        self.other_employee_record = EmploymentRecord.objects.create(
            employee=self.other_employee,
            company=self.pro_company,
            department="HR",
            designation="HR Specialist",
            start_date=date(2024, 2, 1),
            status=EmploymentRecord.Status.ACTIVE,
            onboarded_by=self.pro_employer,
        )

        self.client = APIClient()

    def test_basic_plan_employer_is_denied_employment_history(self):
        self.client.force_authenticate(user=self.basic_employer)
        response = self.client.get(
            f"/api/employer/employees/{self.previous_record.id}/employment-history/"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data.get("feature"), "employment_history_tracking")

    def test_professional_plan_employer_gets_previous_employment_history(self):
        self.client.force_authenticate(user=self.pro_employer)
        response = self.client.get(
            f"/api/employer/employees/{self.current_record.id}/employment-history/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payload = response.json().get("data", {})

        self.assertEqual(payload.get("employee_id"), self.shared_employee.id)
        self.assertEqual(payload.get("employment_record_id"), self.current_record.id)
        self.assertEqual(payload["current_employment"]["id"], self.current_record.id)
        self.assertEqual(
            payload["current_employment"]["status"],
            EmploymentRecord.Status.ACTIVE,
        )
        self.assertEqual(
            payload["current_employment"]["company"]["id"],
            self.pro_company.id,
        )

        history = payload.get("history", [])
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], self.previous_record.id)
        self.assertEqual(history[0]["status"], EmploymentRecord.Status.RESIGNED)
        self.assertEqual(history[0]["company"]["id"], self.basic_company.id)

    def test_professional_plan_history_excludes_current_and_other_employees(self):
        self.client.force_authenticate(user=self.pro_employer)
        response = self.client.get(
            f"/api/employer/employees/{self.current_record.id}/employment-history/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payload = response.json().get("data", {})
        self.assertEqual(payload["current_employment"]["id"], self.current_record.id)

        history = payload.get("history", [])
        returned_ids = {item["id"] for item in history}

        self.assertNotIn(self.current_record.id, returned_ids)
        self.assertNotIn(self.other_employee_record.id, returned_ids)

    def test_professional_plan_returns_current_employment_even_without_previous_history(self):
        employee_user = User.objects.create_user(
            username="current_only_employee_history",
            email="current_only_employee_history@test.com",
            password="testpass123",
            role=User.Role.EMPLOYEE,
        )
        employee = EmployeeProfile.objects.create(
            user=employee_user,
            first_name="Current",
            last_name="Only",
            nin_number="93939393939",
        )
        current_only_record = EmploymentRecord.objects.create(
            employee=employee,
            company=self.pro_company,
            department="Finance",
            designation="Analyst",
            start_date=date(2024, 3, 1),
            status=EmploymentRecord.Status.ACTIVE,
            onboarded_by=self.pro_employer,
        )

        self.client.force_authenticate(user=self.pro_employer)
        response = self.client.get(
            f"/api/employer/employees/{current_only_record.id}/employment-history/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payload = response.json().get("data", {})
        self.assertEqual(payload["current_employment"]["id"], current_only_record.id)
        self.assertEqual(payload.get("history"), [])
