from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from api.companies.models import Company
from api.employees.models import EmployeeProfile
from api.subscriptions.models import CompanySubscription, SubscriptionPlan

User = get_user_model()


class MeEndpointSubscriptionDetailsTests(APITestCase):
	fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

	def setUp(self):
		self.client = APIClient()
		self.user = User.objects.create_user(
			username='me-subscription-employer',
			email='me-subscription@example.com',
			password='testpass123',
			role=User.Role.EMPLOYER,
		)
		self.company = Company.objects.create(
			owner_user=self.user,
			company_name='Me Subscription Co',
			registration_number='MESUB123',
			business_email='billing@mesub.example.com',
		)
		self.client.force_authenticate(user=self.user)

		self.paid_plan = SubscriptionPlan.objects.filter(
			plan_type=SubscriptionPlan.PlanType.BASIC,
			billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
			is_active=True,
		).first()

	def test_me_employee_profile_updates_are_employee_only(self):
		response = self.client.patch(
			'/api/users/me/',
			{'profile': {'designation': 'Engineer'}},
			format='json',
		)
		self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

	def test_me_returns_trial_subscription_details(self):
		now = timezone.now()
		trial_end = now + timedelta(days=10)

		subscription, _ = CompanySubscription.objects.get_or_create(company=self.company)
		subscription.plan = self.paid_plan
		subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
		subscription.is_trial = True
		subscription.trial_started_at = now
		subscription.trial_ends_at = trial_end
		subscription.start_date = now
		subscription.end_date = trial_end
		subscription.next_payment_date = trial_end
		subscription.next_billing_date = trial_end
		subscription.save(
			update_fields=[
				'plan',
				'status',
				'is_trial',
				'trial_started_at',
				'trial_ends_at',
				'start_date',
				'end_date',
				'next_payment_date',
				'next_billing_date',
				'updated_at',
			]
		)

		response = self.client.get('/api/users/me/')
		self.assertEqual(response.status_code, status.HTTP_200_OK)

		data = response.data['data']
		self.assertIsNone(data['profile'])
		self.assertIn('subscription', data)
		self.assertIsNotNone(data['subscription'])
		self.assertEqual(data['subscription']['status'], CompanySubscription.SubscriptionStatus.TRIAL)
		self.assertTrue(data['subscription']['is_trial'])
		self.assertIsNotNone(data['subscription']['trial_started_at'])
		self.assertIsNotNone(data['subscription']['trial_ends_at'])
		self.assertIsNotNone(data['subscription']['trial_days_remaining'])
		self.assertEqual(data['subscription']['end_date'], data['subscription']['trial_ends_at'])

	def test_me_returns_non_trial_subscription_details(self):
		now = timezone.now()
		next_payment = now + timedelta(days=30)

		subscription, _ = CompanySubscription.objects.get_or_create(company=self.company)
		subscription.plan = self.paid_plan
		subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
		subscription.is_trial = False
		subscription.trial_started_at = None
		subscription.trial_ends_at = None
		subscription.start_date = now
		subscription.end_date = next_payment
		subscription.next_payment_date = next_payment
		subscription.next_billing_date = next_payment
		subscription.save(
			update_fields=[
				'plan',
				'status',
				'is_trial',
				'trial_started_at',
				'trial_ends_at',
				'start_date',
				'end_date',
				'next_payment_date',
				'next_billing_date',
				'updated_at',
			]
		)

		response = self.client.get('/api/users/me/')
		self.assertEqual(response.status_code, status.HTTP_200_OK)

		data = response.data['data']
		self.assertIn('subscription', data)
		self.assertIsNotNone(data['subscription'])
		self.assertEqual(data['subscription']['status'], CompanySubscription.SubscriptionStatus.ACTIVE)
		self.assertFalse(data['subscription']['is_trial'])
		self.assertIsNone(data['subscription']['trial_started_at'])
		self.assertIsNone(data['subscription']['trial_ends_at'])
		self.assertIsNone(data['subscription']['trial_days_remaining'])


class MeEmployeeProfileTests(APITestCase):
	def setUp(self):
		self.client = APIClient()
		self.user = User.objects.create_user(
			username='me-employee-profile',
			email='me-employee-profile@example.com',
			password='testpass123',
			role=User.Role.EMPLOYEE,
		)
		self.profile = EmployeeProfile.objects.create(
			user=self.user,
			first_name='Ada',
			last_name='Lovelace',
			nin_number='EMPLOYEEPROFILE001',
			designation='Analyst',
			industry='Technology',
		)
		self.client.force_authenticate(user=self.user)

	def test_me_returns_employee_profile(self):
		response = self.client.get('/api/users/me/')
		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.assertEqual(
			response.data['data']['profile'],
			{
				'first_name': 'Ada',
				'last_name': 'Lovelace',
				'designation': 'Analyst',
				'industry': 'Technology',
			},
		)

	def test_patch_updates_fields_inside_profile(self):
		response = self.client.patch(
			'/api/users/me/',
			{
				'profile': {
					'first_name': 'Grace',
					'last_name': 'Hopper',
					'designation': 'Computer Scientist',
					'industry': 'Software',
				}
			},
			format='json',
		)
		self.assertEqual(response.status_code, status.HTTP_200_OK)
		self.profile.refresh_from_db()
		self.assertEqual(self.profile.first_name, 'Grace')
		self.assertEqual(self.profile.last_name, 'Hopper')
		self.assertEqual(self.profile.designation, 'Computer Scientist')
		self.assertEqual(self.profile.industry, 'Software')
		self.assertEqual(response.data['data']['profile']['first_name'], 'Grace')
