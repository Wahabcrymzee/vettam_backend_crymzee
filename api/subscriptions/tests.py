"""
Example test cases for subscription system using fixtures.
Demonstrates how to use subscription_plans fixture in tests.
"""

from datetime import timedelta
from decimal import Decimal
import json

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.test import override_settings
from unittest.mock import patch, Mock
from rest_framework.test import APITestCase, APIClient
from rest_framework import status
from rest_framework.exceptions import ValidationError

from api.notifications.models import Notification
from api.subscriptions.models import (
    SubscriptionPlan,
    CompanySubscription,
    PaymentTransaction,
    SubscriptionHistory,
)
from api.subscriptions.serializers import AdminSubscriptionPlanSerializer
from api.subscriptions.services.trial_billing import process_trial_and_authorization_renewals
from api.companies.models import Company

User = get_user_model()


class SubscriptionPlanFixtureTestCase(TestCase):
    """Test case that uses the subscription plans fixture."""
    
    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']
    
    def test_fixture_loads_all_plans(self):
        """Test that fixture loads expected core plans (count can evolve)."""
        plans = SubscriptionPlan.objects.all()
        self.assertGreaterEqual(plans.count(), 9)
    
    def test_basic_plans_loaded(self):
        """Test that all 3 basic plans are loaded."""
        basic_plans = SubscriptionPlan.objects.filter(plan_type='basic')
        self.assertEqual(basic_plans.count(), 3)
    
    def test_professional_plans_loaded(self):
        """Test that all 3 professional plans are loaded."""
        professional_plans = SubscriptionPlan.objects.filter(plan_type='professional')
        self.assertEqual(professional_plans.count(), 3)
    
    def test_enterprise_plans_loaded(self):
        """Test that all 3 enterprise plans are loaded."""
        enterprise_plans = SubscriptionPlan.objects.filter(plan_type='enterprise')
        self.assertEqual(enterprise_plans.count(), 3)
    
    def test_basic_monthly_plan(self):
        """Test basic monthly plan core shape."""
        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        self.assertEqual(plan.plan_type, 'basic')
        self.assertEqual(plan.billing_interval, 'monthly')
        self.assertEqual(plan.max_employees, 10)
        self.assertGreater(plan.price, 0)
        self.assertTrue(plan.is_active)
    
    def test_professional_monthly_plan(self):
        """Test professional monthly plan core shape."""
        plan = SubscriptionPlan.objects.get(name='Professional Monthly')
        self.assertEqual(plan.plan_type, 'professional')
        self.assertEqual(plan.billing_interval, 'monthly')
        self.assertEqual(plan.max_employees, 50)
        self.assertGreater(plan.price, 0)
    
    def test_enterprise_annual_plan(self):
        """Test enterprise annual plan core shape."""
        plan = SubscriptionPlan.objects.get(name='Enterprise Annual')
        self.assertEqual(plan.plan_type, 'enterprise')
        self.assertEqual(plan.billing_interval, 'annual')
        self.assertEqual(plan.max_employees, 999999)
        self.assertGreater(plan.price, 0)
    
    def test_all_plans_have_features(self):
        """Test that all plans have features defined."""
        plans = SubscriptionPlan.objects.all()
        for plan in plans:
            self.assertIsNotNone(plan.features)
            self.assertGreater(len(plan.features), 0)
    
    def test_all_plans_have_paystack_codes(self):
        """Test that all plans have Paystack plan codes."""
        plans = SubscriptionPlan.objects.all()
        for plan in plans:
            self.assertIsNotNone(plan.paystack_plan_code)
            self.assertTrue(plan.paystack_plan_code.startswith('PLN_'))


class SubscriptionAPIWithFixtureTestCase(APITestCase):
    """API test cases using the subscription plans fixture."""
    
    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']
    
    def setUp(self):
        """Set up test client and create test user with company."""
        self.client = APIClient()
        
        # Create a test user
        self.user = User.objects.create_user(
            username='employer_test@example.com_employer',
            email='employer@test.com',
            password='testpass123',
            role=User.Role.EMPLOYER,
        )
        
        # Create a company owned by this user
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name='Test Company',
            registration_number='REG12345',
            business_email='company@test.com'
        )
        
        # Get token for the user (if using token auth)
        self.client.force_authenticate(user=self.user)
    
    @override_settings(
        TRIAL_ENABLED=False,
        TRIAL_PERIOD_DAYS=21,
        TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA='99',
        TRIAL_PAYMENT_RETRY_LIMIT=5,
        TRIAL_PAYMENT_RETRY_INTERVAL_HOURS=12,
        TRIAL_BILLING_HOUR=4,
    )
    def test_get_admin_plans_includes_trial_metadata(self):
        """Test that the admin plans endpoint exposes trial configuration metadata."""
        admin_user = User.objects.create_user(
            username='admin_plans_user',
            email='admin-plans@example.com',
            password='testpass123',
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=admin_user)

        response = self.client.get('/api/subscriptions/admin/plans/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('plans', response.data)
        self.assertIn('trial_enabled', response.data)
        self.assertIn('trial_period_days', response.data)
        self.assertIn('trial_authorization_setup_amount_naira', response.data)
        self.assertIn('trial_payment_retry_limit', response.data)
        self.assertIn('trial_payment_retry_interval_hours', response.data)
        self.assertIn('trial_billing_hour', response.data)

        self.assertFalse(response.data['trial_enabled'])
        self.assertEqual(response.data['trial_period_days'], 21)
        self.assertEqual(response.data['trial_authorization_setup_amount_naira'], '99')
        self.assertEqual(response.data['trial_payment_retry_limit'], 5)
        self.assertEqual(response.data['trial_payment_retry_interval_hours'], 12)
        self.assertEqual(response.data['trial_billing_hour'], 4)
        self.assertGreaterEqual(len(response.data['plans']), 9)

    @override_settings(
        TRIAL_ENABLED=False,
        TRIAL_PERIOD_DAYS=21,
        TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA='99',
        TRIAL_PAYMENT_RETRY_LIMIT=5,
        TRIAL_PAYMENT_RETRY_INTERVAL_HOURS=12,
        TRIAL_BILLING_HOUR=4,
    )
    def test_get_available_plans(self):
        """Test getting list of available plans via API with trial metadata."""
        response = self.client.get('/api/subscriptions/employer/plans/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertIn('plans', response.data)
        self.assertIn('trial_enabled', response.data)
        self.assertIn('trial_period_days', response.data)
        self.assertIn('trial_authorization_setup_amount_naira', response.data)
        self.assertIn('trial_payment_retry_limit', response.data)
        self.assertIn('trial_payment_retry_interval_hours', response.data)
        self.assertIn('trial_billing_hour', response.data)

        self.assertFalse(response.data['trial_enabled'])
        self.assertEqual(response.data['trial_period_days'], 21)
        self.assertEqual(response.data['trial_authorization_setup_amount_naira'], '99')
        self.assertEqual(response.data['trial_payment_retry_limit'], 5)
        self.assertEqual(response.data['trial_payment_retry_interval_hours'], 12)
        self.assertEqual(response.data['trial_billing_hour'], 4)

        self.assertGreaterEqual(len(response.data['plans']), 9)

        first_plan = response.data['plans'][0]
        self.assertIn('promotional_subscriptions_taken', first_plan)
        self.assertIn('promotional_max_subscriptions', first_plan)
        self.assertIn('promotional_remaining_slots', first_plan)
        self.assertIn('promotional_limit_reached', first_plan)
    
    def test_get_plans_by_type(self):
        """Test getting plans grouped by type."""
        response = self.client.get('/api/subscriptions/employer/plans/by-type/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_types = {item['plan_type'] for item in response.data}
        self.assertTrue({'basic', 'professional', 'enterprise'}.issubset(returned_types))
    
    def test_current_subscription_no_subscription(self):
        """Company creation signal auto-allocates free subscription."""
        response = self.client.get('/api/subscriptions/employer/subscription/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('status', response.data)
        self.assertIn(response.data['status'], ['active', 'trial'])

    @patch('api.subscriptions.views.PaystackService.initialize_subscription_payment')
    def test_initialize_payment(self, mock_initialize_payment):
        """Free active subscription should block direct initialize flow."""
        mock_initialize_payment.return_value = {
            'status': True,
            'data': {
                'access_code': 'access_code_test_123',
                'authorization_url': 'https://paystack.test/authorize/abc',
            },
        }
    
        # Get first plan
        plan = SubscriptionPlan.objects.first()
        
        data = {
            'plan_id': plan.id,
            'callback_url': 'https://example.com/callback'
        }
        
        response = self.client.post(
            '/api/subscriptions/employer/payments/initialize/',
            data,
            format='json'
        )
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('active subscription', response.data['error'])


class SubscriptionPlanUpdateTestCase(TestCase):
    """Test case showing how to update fixture after making changes."""
    
    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']
    
    def test_update_plan_price(self):
        """Test updating a plan price (would need fixture update)."""
        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        original_price = plan.price
        
        # Update price
        plan.price = 6000
        plan.save()
        
        # Verify change
        updated_plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        self.assertEqual(updated_plan.price, 6000)
        self.assertNotEqual(updated_plan.price, original_price)
        
        # Note: To persist this change to fixture, run:
        # python manage.py dumpdata subscriptions.subscriptionplan --indent 2 > api/subscriptions/fixtures/subscription_plans.json
    
    def test_deactivate_plan(self):
        """Test deactivating a plan."""
        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        plan.is_active = False
        plan.save()
        
        # Verify deactivation
        updated_plan = SubscriptionPlan.objects.get(pk=plan.pk)
        self.assertFalse(updated_plan.is_active)


class AdminSubscriptionPlanPaystackSyncTestCase(TestCase):
    """Ensure admin plan updates are mirrored to Paystack."""

    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

    @patch('api.subscriptions.serializers.PaystackService.update_plan_from_local')
    def test_admin_update_syncs_paystack_when_plan_fields_change(self, mock_update_plan):
        mock_update_plan.return_value = {'status': True, 'message': 'ok'}

        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        serializer = AdminSubscriptionPlanSerializer(
            instance=plan,
            data={
                'name': 'Basic Monthly Plus',
                'plan_type': plan.plan_type,
                'billing_interval': plan.billing_interval,
                'description': plan.description,
                'features': plan.features,
                'max_employees': plan.max_employees,
                'price': '5500.00',
                'is_active': plan.is_active,
            },
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        serializer.save()

        plan.refresh_from_db()
        self.assertEqual(plan.name, 'Basic Monthly Plus')
        self.assertEqual(str(plan.price), '5500.00')
        mock_update_plan.assert_called_once()
        _, kwargs = mock_update_plan.call_args
        self.assertEqual(set(kwargs['changed_fields'].keys()), {'name', 'price'})

    @patch('api.subscriptions.serializers.PaystackService.update_plan_from_local')
    def test_admin_update_rolls_back_when_paystack_sync_fails(self, mock_update_plan):
        mock_update_plan.return_value = {'status': False, 'message': 'Temporary Paystack outage'}

        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        original_name = plan.name

        serializer = AdminSubscriptionPlanSerializer(
            instance=plan,
            data={
                'name': 'Basic Monthly New Name',
                'plan_type': plan.plan_type,
                'billing_interval': plan.billing_interval,
                'description': plan.description,
                'features': plan.features,
                'max_employees': plan.max_employees,
                'price': str(plan.price),
                'is_active': plan.is_active,
            },
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with self.assertRaises(ValidationError):
            serializer.save()

        plan.refresh_from_db()
        self.assertEqual(plan.name, original_name)

    @patch('api.subscriptions.serializers.PaystackService.update_plan_from_local')
    def test_admin_update_skips_paystack_for_non_paystack_fields(self, mock_update_plan):
        mock_update_plan.return_value = {'status': True, 'message': 'ok'}

        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        serializer = AdminSubscriptionPlanSerializer(
            instance=plan,
            data={
                'name': plan.name,
                'plan_type': plan.plan_type,
                'billing_interval': plan.billing_interval,
                'description': plan.description,
                'features': plan.features,
                'max_employees': plan.max_employees + 5,
                'price': str(plan.price),
                'is_active': plan.is_active,
            },
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        serializer.save()

        plan.refresh_from_db()
        self.assertEqual(plan.max_employees, 15)
        mock_update_plan.assert_not_called()


class SubscriptionIntegrationTestCase(TestCase):
    """Integration tests for subscription workflow."""
    
    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']
    
    def setUp(self):
        """Set up test data."""
        self.user = User.objects.create_user(
            username='integration_test@test.com_employer',
            email='test@test.com',
            password='testpass',
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name='Integration Test Co',
            registration_number='INT12345',
            business_email='test@company.com'
        )
        self.plan = SubscriptionPlan.objects.get(name='Basic Monthly')
    
    def test_subscription_workflow(self):
        """Test complete subscription workflow."""
        # 1. Company creation signal assigns a free subscription.
        self.assertTrue(hasattr(self.company, 'subscription'))
        existing_subscription = self.company.subscription
        self.assertIsNotNone(existing_subscription)
        
        # 2. Promote the existing subscription to a paid plan for workflow assertions.
        existing_subscription.plan = self.plan
        existing_subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
        existing_subscription.save(update_fields=['plan', 'status', 'updated_at'])
        subscription = existing_subscription
        
        # 3. Verify subscription is active
        self.assertTrue(subscription.is_active())
        self.assertEqual(subscription.plan, self.plan)
        
        # 4. Create payment transaction
        transaction = PaymentTransaction.objects.create(
            company=self.company,
            subscription=subscription,
            plan=self.plan,
            amount=self.plan.price,
            reference='TEST-REF-001',
            status=PaymentTransaction.TransactionStatus.SUCCESS,
            transaction_type=PaymentTransaction.TransactionType.NEW_SUBSCRIPTION,
            initiated_by=self.user
        )
        
        # 5. Verify transaction
        self.assertEqual(transaction.status, 'success')
        self.assertEqual(transaction.amount, self.plan.price)


class PromotionalPlanHierarchyTestCase(TestCase):
    """Validate promotional plan participates in upgrade/downgrade hierarchy."""

    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

    def setUp(self):
        self.promotional, _ = SubscriptionPlan.objects.get_or_create(
            plan_type=SubscriptionPlan.PlanType.PROMOTIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            defaults={
                'name': 'Promotional Monthly',
                'description': 'Temporary all-access promotional plan',
                'features': ['All access'],
                'max_employees': 999999,
                'price': '1.00',
                'paystack_plan_code': 'PLN_PROMOTIONAL_MONTHLY_TEST',
                'is_active': True,
            }
        )

    def test_promotional_is_higher_than_enterprise(self):
        enterprise = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.ENTERPRISE,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            is_active=True,
        ).first()
        self.assertIsNotNone(enterprise)
        self.assertEqual(
            self.promotional.compare_to(enterprise),
            SubscriptionPlan.PlanChangeType.UPGRADE,
        )

    def test_enterprise_sees_promotional_as_upgrade_option(self):
        enterprise = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.ENTERPRISE,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            is_active=True,
        ).first()
        self.assertIsNotNone(enterprise)

        upgrade_ids = set(SubscriptionPlan.get_upgrade_options(enterprise).values_list('id', flat=True))
        self.assertIn(self.promotional.id, upgrade_ids)


class PromotionalPlanLimitValidationTestCase(APITestCase):
    """Validate promotional cap guard for new subscription initialization."""

    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='promo_limit_test_user',
            email='promo-limit@test.com',
            password='testpass123',
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name='Promo Limit Co',
            registration_number='PROMO12345',
            business_email='promo-limit@company.com',
        )
        self.client.force_authenticate(user=self.user)

    @patch('api.subscriptions.views.SubscriptionPlan.can_company_subscribe_promotional')
    @patch('api.subscriptions.views.SubscriptionPlan.get_promotional_taken_count')
    @patch('api.subscriptions.views.SubscriptionPlan.get_promotional_limit')
    def test_initialize_rejects_promotional_when_limit_reached(self, mock_limit, mock_taken, mock_can_subscribe):
        mock_limit.return_value = 30
        mock_taken.return_value = 30
        mock_can_subscribe.return_value = False

        promotional_plan = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.PROMOTIONAL,
            is_active=True,
        ).first()
        self.assertIsNotNone(promotional_plan)

        response = self.client.post(
            '/api/subscriptions/employer/payments/initialize/',
            {'plan_id': promotional_plan.id},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Promotional plan is no longer available', response.data['error'])
        self.assertEqual(response.data['promotional_subscriptions_taken'], 30)
        self.assertEqual(response.data['promotional_max_subscriptions'], 30)
        self.assertEqual(response.data['promotional_remaining_slots'], 0)


class TrialSubscriptionApiFlowTests(APITestCase):
    """Validate trial setup and verification flow through API endpoints."""

    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='trial-api-employer',
            email='trial-api@example.com',
            password='testpass123',
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name='Trial API Co',
            registration_number='TRIALAPI123',
            business_email='billing@trial-api.example.com',
        )
        self.client.force_authenticate(user=self.user)

        self.free_plan = SubscriptionPlan.objects.create(
            name='Free Plan Test',
            plan_type=SubscriptionPlan.PlanType.FREE,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description='Free trial baseline',
            features=['Starter access'],
            max_employees=2,
            price='0.00',
            paystack_plan_code='PLN_FREE_TRIAL_API_TEST',
            is_active=True,
        )
        self.paid_plan = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            is_active=True,
        ).first()
        self.assertIsNotNone(self.paid_plan)

        self.subscription, _ = CompanySubscription.objects.get_or_create(
            company=self.company,
            defaults={
                'plan': self.free_plan,
                'status': CompanySubscription.SubscriptionStatus.ACTIVE,
            },
        )
        self.subscription.plan = self.free_plan
        self.subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
        self.subscription.save(update_fields=['plan', 'status', 'updated_at'])

    @patch('api.subscriptions.views.PaystackService.initialize_trial_authorization')
    def test_upgrade_starts_trial_authorization_setup(self, mock_initialize_trial_auth):
        mock_initialize_trial_auth.return_value = {
            'status': True,
            'data': {
                'access_code': 'access_test_123',
                'authorization_url': 'https://paystack.test/checkout/abc',
            }
        }

        response = self.client.post(
            '/api/subscriptions/employer/subscription/upgrade/',
            {
                'new_plan_id': self.paid_plan.id,
                'callback_url': 'https://example.com/billing/callback',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['trial_setup'])
        self.assertIn('reference', response.data)
        self.assertIn('authorization_url', response.data)
        self.assertIn('access_code', response.data)

        txn = PaymentTransaction.objects.get(reference=response.data['reference'])
        self.assertEqual(txn.transaction_type, PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP)
        self.assertEqual(txn.status, PaymentTransaction.TransactionStatus.PENDING)
        self.assertEqual(txn.plan_id, self.paid_plan.id)

    @override_settings(
        TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA='0',
        PAYSTACK_MIN_TRANSACTION_AMOUNT_NAIRA='1.00',
    )
    @patch('api.subscriptions.views.PaystackService.initialize_trial_authorization')
    def test_upgrade_uses_minimum_amount_when_trial_setup_amount_is_zero(self, mock_initialize_trial_auth):
        mock_initialize_trial_auth.return_value = {
            'status': True,
            'data': {
                'access_code': 'access_test_456',
                'authorization_url': 'https://paystack.test/checkout/xyz',
            }
        }

        response = self.client.post(
            '/api/subscriptions/employer/subscription/upgrade/',
            {
                'new_plan_id': self.paid_plan.id,
                'callback_url': 'https://example.com/billing/callback',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        txn = PaymentTransaction.objects.get(reference=response.data['reference'])
        self.assertEqual(str(txn.amount), '1.00')

        _, kwargs = mock_initialize_trial_auth.call_args
        self.assertEqual(str(kwargs['amount_naira']), '1.00')

    @override_settings(PAYSTACK_ALLOWED_CHANNELS='card,bank')
    @patch('api.subscriptions.paystack.PaystackAPI.initialize_transaction')
    def test_trial_authorization_initialization_passes_allowed_channels(self, mock_initialize_transaction):
        mock_initialize_transaction.return_value = {
            'status': True,
            'data': {
                'access_code': 'access_test_channels',
                'authorization_url': 'https://paystack.test/checkout/channels',
            },
        }

        from api.subscriptions.paystack import PaystackService

        service = PaystackService()
        service.initialize_trial_authorization(
            company=self.company,
            plan=self.paid_plan,
            user_email=self.user.email,
            reference='TRIAL-CHANNELS-REF',
            amount_naira=Decimal('1.00'),
        )

        _, kwargs = mock_initialize_transaction.call_args
        self.assertEqual(kwargs['channels'], ['card', 'bank'])

    @patch('api.subscriptions.views.PaystackService.initialize_trial_authorization')
    def test_upgrade_returns_paystack_validation_message_and_next_step(self, mock_initialize_trial_auth):
        mock_initialize_trial_auth.return_value = {
            'status': False,
            'message': 'Paystack API error: 400',
            'details': {
                'status': False,
                'message': 'No active channel to process transaction. Please contact merchant',
                'meta': {'nextStep': "Ensure that the value(s) you're passing are valid."},
                'type': 'validation_error',
                'code': 'invalid_params',
            },
        }

        response = self.client.post(
            '/api/subscriptions/employer/subscription/upgrade/',
            {
                'new_plan_id': self.paid_plan.id,
                'callback_url': 'https://example.com/billing/callback',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data['error'],
            'No active channel to process transaction. Please contact merchant',
        )
        self.assertEqual(
            response.data['next_step'],
            "Ensure that the value(s) you're passing are valid.",
        )
        self.assertEqual(response.data['provider_code'], 'invalid_params')

    @patch('api.subscriptions.paystack.PaystackAPI.verify_transaction')
    def test_verify_trial_authorization_starts_trial(self, mock_verify_transaction):
        reference = 'TRIAL-AUTH-REF-001'
        PaymentTransaction.objects.create(
            reference=reference,
            company=self.company,
            subscription=self.subscription,
            plan=self.paid_plan,
            amount='0.00',
            status=PaymentTransaction.TransactionStatus.PENDING,
            transaction_type=PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP,
            initiated_by=self.user,
        )

        mock_verify_transaction.return_value = {
            'status': True,
            'data': {
                'status': 'success',
                'authorization': {
                    'authorization_code': 'AUTH_test_123',
                    'signature': 'SIG_test_123',
                    'reusable': True,
                    'last4': '4242',
                    'exp_month': '12',
                    'exp_year': '2032',
                    'brand': 'visa',
                },
                'customer': {
                    'customer_code': 'CUS_test_123',
                },
            }
        }

        response = self.client.post(
            '/api/subscriptions/employer/payments/verify/',
            {'reference': reference},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['message'], 'Trial started successfully.')

        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.TRIAL)
        self.assertTrue(self.subscription.is_trial)
        self.assertTrue(self.subscription.is_user_before_trialed)
        self.assertTrue(response.data['subscription']['is_user_before_trialed'])
        self.assertEqual(self.subscription.plan_id, self.paid_plan.id)
        self.assertEqual(self.subscription.authorization_code, 'AUTH_test_123')
        self.assertEqual(self.subscription.authorization_signature, 'SIG_test_123')
        self.assertEqual(self.subscription.paystack_customer_code, 'CUS_test_123')
        self.assertIsNotNone(self.subscription.trial_started_at)
        self.assertIsNotNone(self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.next_billing_date, self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.end_date, self.subscription.trial_ends_at)

        txn = PaymentTransaction.objects.get(reference=reference)
        self.assertEqual(txn.status, PaymentTransaction.TransactionStatus.SUCCESS)
        self.assertEqual(txn.subscription_id, self.subscription.id)

        self.assertTrue(
            Notification.objects.filter(
                user=self.user,
                notification_type=Notification.NotificationType.TRIAL_STARTED,
                ref_id=self.subscription.id,
            ).exists()
        )

    @patch('api.subscriptions.paystack.PaystackAPI.verify_webhook_signature')
    def test_webhook_charge_success_trial_authorization_starts_trial(self, mock_verify_webhook_signature):
        reference = 'TRIAL-WEBHOOK-REF-001'
        PaymentTransaction.objects.create(
            reference=reference,
            company=self.company,
            subscription=self.subscription,
            plan=self.paid_plan,
            amount='0.00',
            status=PaymentTransaction.TransactionStatus.PENDING,
            transaction_type=PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP,
            initiated_by=self.user,
        )

        mock_verify_webhook_signature.return_value = True
        payload = {
            'event': 'charge.success',
            'data': {
                'reference': reference,
                'status': 'success',
                'authorization': {
                    'authorization_code': 'AUTH_webhook_trial_123',
                    'signature': 'SIG_webhook_trial_123',
                    'reusable': True,
                    'last4': '1111',
                    'exp_month': '09',
                    'exp_year': '2031',
                    'brand': 'visa',
                },
                'customer': {
                    'customer_code': 'CUS_webhook_trial_123',
                },
            },
        }

        response = self.client.post(
            '/api/subscriptions/webhook/',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE='valid-signature',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.subscription.refresh_from_db()

        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.TRIAL)
        self.assertTrue(self.subscription.is_trial)
        self.assertTrue(self.subscription.is_user_before_trialed)
        self.assertEqual(self.subscription.plan_id, self.paid_plan.id)
        self.assertEqual(self.subscription.authorization_code, 'AUTH_webhook_trial_123')
        self.assertEqual(self.subscription.authorization_signature, 'SIG_webhook_trial_123')
        self.assertEqual(self.subscription.paystack_customer_code, 'CUS_webhook_trial_123')
        self.assertIsNotNone(self.subscription.trial_started_at)
        self.assertIsNotNone(self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.next_billing_date, self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.next_payment_date, self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.end_date, self.subscription.trial_ends_at)

        txn = PaymentTransaction.objects.get(reference=reference)
        self.assertEqual(txn.status, PaymentTransaction.TransactionStatus.SUCCESS)
        self.assertEqual(txn.subscription_id, self.subscription.id)

    @patch('api.subscriptions.paystack.PaystackAPI.verify_transaction')
    def test_verify_trial_authorization_rejects_non_reusable_card(self, mock_verify_transaction):
        reference = 'TRIAL-AUTH-REF-002'
        txn = PaymentTransaction.objects.create(
            reference=reference,
            company=self.company,
            subscription=self.subscription,
            plan=self.paid_plan,
            amount='0.00',
            status=PaymentTransaction.TransactionStatus.PENDING,
            transaction_type=PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP,
            initiated_by=self.user,
        )

        mock_verify_transaction.return_value = {
            'status': True,
            'data': {
                'status': 'success',
                'authorization': {
                    'authorization_code': 'AUTH_non_reusable',
                    'signature': 'SIG_non_reusable',
                    'reusable': False,
                },
            }
        }

        response = self.client.post(
            '/api/subscriptions/employer/payments/verify/',
            {'reference': reference},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Card authorization is not reusable', response.data['error'])

        txn.refresh_from_db()
        self.assertEqual(txn.status, PaymentTransaction.TransactionStatus.FAILED)

    @patch('api.subscriptions.paystack.PaystackAPI.verify_transaction')
    def test_verify_upgrade_while_on_trial_clears_trial_fields(self, mock_verify_transaction):
        trial_started_at = timezone.now() - timedelta(days=3)
        trial_ends_at = timezone.now() + timedelta(days=27)

        self.subscription.plan = self.paid_plan
        self.subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
        self.subscription.is_trial = True
        self.subscription.trial_started_at = trial_started_at
        self.subscription.trial_ends_at = trial_ends_at
        self.subscription.next_billing_date = trial_ends_at
        self.subscription.next_payment_date = trial_ends_at
        self.subscription.end_date = trial_ends_at
        self.subscription.save(
            update_fields=[
                'plan',
                'status',
                'is_trial',
                'trial_started_at',
                'trial_ends_at',
                'next_billing_date',
                'next_payment_date',
                'end_date',
                'updated_at',
            ]
        )

        upgrade_plan = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            is_active=True,
        ).first()
        self.assertIsNotNone(upgrade_plan)

        reference = 'UPGRADE-TRIAL-CLEAR-001'
        PaymentTransaction.objects.create(
            reference=reference,
            company=self.company,
            subscription=self.subscription,
            plan=upgrade_plan,
            amount=upgrade_plan.price,
            status=PaymentTransaction.TransactionStatus.PENDING,
            transaction_type=PaymentTransaction.TransactionType.UPGRADE,
            initiated_by=self.user,
        )

        mock_verify_transaction.return_value = {
            'status': True,
            'data': {
                'status': 'success',
                'subscription': {
                    'subscription_code': 'SUB_upgrade_trial_001',
                    'email_token': 'EMAIL_TOKEN_upgrade_trial_001',
                },
                'customer': {
                    'customer_code': 'CUS_upgrade_trial_001',
                },
            }
        }

        response = self.client.post(
            '/api/subscriptions/employer/payments/verify/',
            {'reference': reference},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.plan_id, upgrade_plan.id)
        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.ACTIVE)
        self.assertFalse(self.subscription.is_trial)
        self.assertIsNone(self.subscription.trial_started_at)
        self.assertIsNone(self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.trial_charge_retry_count, 0)
        self.assertIsNone(self.subscription.next_trial_charge_retry_at)
        self.assertIsNotNone(self.subscription.next_payment_date)
        self.assertEqual(self.subscription.end_date, self.subscription.next_payment_date)

    def test_lateral_switch_while_on_trial_clears_trial_fields(self):
        current_trial_plan = SubscriptionPlan.objects.create(
            name='Basic Custom Trial Current',
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval='custom_a',
            description='Custom interval trial source plan',
            features=['feature-a'],
            max_employees=10,
            price='15000.00',
            paystack_plan_code='PLN_BASIC_CUSTOM_TRIAL_CURRENT',
            is_active=True,
        )
        lateral_target_plan = SubscriptionPlan.objects.create(
            name='Basic Custom Trial Target',
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval='custom_b',
            description='Custom interval lateral target plan',
            features=['feature-b'],
            max_employees=10,
            price='15000.00',
            paystack_plan_code='PLN_BASIC_CUSTOM_TRIAL_TARGET',
            is_active=True,
        )

        trial_started_at = timezone.now() - timedelta(days=2)
        trial_ends_at = timezone.now() + timedelta(days=28)
        self.subscription.plan = current_trial_plan
        self.subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
        self.subscription.is_trial = True
        self.subscription.trial_started_at = trial_started_at
        self.subscription.trial_ends_at = trial_ends_at
        self.subscription.next_payment_date = trial_ends_at
        self.subscription.next_billing_date = trial_ends_at
        self.subscription.end_date = trial_ends_at
        self.subscription.save(
            update_fields=[
                'plan',
                'status',
                'is_trial',
                'trial_started_at',
                'trial_ends_at',
                'next_payment_date',
                'next_billing_date',
                'end_date',
                'updated_at',
            ]
        )

        response = self.client.post(
            '/api/subscriptions/employer/subscription/upgrade/',
            {'new_plan_id': lateral_target_plan.id},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('Successfully switched', response.data['message'])

        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.plan_id, lateral_target_plan.id)
        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.ACTIVE)
        self.assertFalse(self.subscription.is_trial)
        self.assertIsNone(self.subscription.trial_started_at)
        self.assertIsNone(self.subscription.trial_ends_at)
        self.assertEqual(self.subscription.trial_charge_retry_count, 0)
        self.assertIsNone(self.subscription.next_trial_charge_retry_at)
        self.assertIsNotNone(self.subscription.next_payment_date)
        self.assertEqual(self.subscription.end_date, self.subscription.next_payment_date)

    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    @patch('api.subscriptions.paystack.PaystackAPI.verify_transaction')
    def test_full_trial_to_first_charge_flow_after_30_days(self, mock_verify_transaction, mock_charge_saved_authorization):
        """
        End-to-end flow:
        1) User completes TRIAL_AUTH_SETUP verification and enters trial.
        2) Trial reaches due date (simulated by moving trial_ends_at to past).
        3) Billing processor charges saved authorization and converts trial -> active.
        """
        reference = 'TRIAL-E2E-REF-001'
        PaymentTransaction.objects.create(
            reference=reference,
            company=self.company,
            subscription=self.subscription,
            plan=self.paid_plan,
            amount='50.00',
            status=PaymentTransaction.TransactionStatus.PENDING,
            transaction_type=PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP,
            initiated_by=self.user,
        )

        mock_verify_transaction.return_value = {
            'status': True,
            'data': {
                'status': 'success',
                'authorization': {
                    'authorization_code': 'AUTH_trial_e2e_123',
                    'signature': 'SIG_trial_e2e_123',
                    'reusable': True,
                    'last4': '4242',
                    'exp_month': '12',
                    'exp_year': '2032',
                    'brand': 'visa',
                },
                'customer': {
                    'customer_code': 'CUS_trial_e2e_123',
                },
            }
        }

        print('\n[TRIAL-FLOW] STEP 1: Verifying trial authorization setup...')
        verify_response = self.client.post(
            '/api/subscriptions/employer/payments/verify/',
            {'reference': reference},
            format='json',
        )
        print(f"[TRIAL-FLOW] Verify response status: {verify_response.status_code}")
        print(f"[TRIAL-FLOW] Verify response body: {verify_response.data}")

        self.assertEqual(verify_response.status_code, status.HTTP_200_OK)

        self.subscription.refresh_from_db()
        print(
            "[TRIAL-FLOW] Trial created:",
            {
                'status': self.subscription.status,
                'is_trial': self.subscription.is_trial,
                'trial_started_at': self.subscription.trial_started_at,
                'trial_ends_at': self.subscription.trial_ends_at,
                'next_billing_date': self.subscription.next_billing_date,
                'end_date': self.subscription.end_date,
            },
        )

        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.TRIAL)
        self.assertTrue(self.subscription.is_trial)
        self.assertIsNotNone(self.subscription.trial_started_at)
        self.assertIsNotNone(self.subscription.trial_ends_at)

        trial_duration_days = (self.subscription.trial_ends_at - self.subscription.trial_started_at).days
        self.assertGreaterEqual(trial_duration_days, 29)
        self.assertLessEqual(trial_duration_days, 30)

        print('[TRIAL-FLOW] STEP 2: Simulating trial expiry (after 30 days)...')
        due_time = timezone.now() - timedelta(minutes=2)
        self.subscription.trial_ends_at = due_time
        self.subscription.next_billing_date = due_time
        self.subscription.next_payment_date = due_time
        self.subscription.next_trial_charge_retry_at = None
        self.subscription.save(
            update_fields=[
                'trial_ends_at',
                'next_billing_date',
                'next_payment_date',
                'next_trial_charge_retry_at',
                'updated_at',
            ]
        )

        mock_charge_saved_authorization.return_value = {
            'status': True,
            'data': {
                'status': 'success',
                'gateway_response': 'Approved',
            },
        }

        print('[TRIAL-FLOW] STEP 3: Running trial billing processor...')
        billing_result = process_trial_and_authorization_renewals()
        print(
            "[TRIAL-FLOW] Billing result:",
            {
                'trial_due_found': billing_result.trial_due_found,
                'trial_charged_successfully': billing_result.trial_charged_successfully,
                'trial_charge_failed': billing_result.trial_charge_failed,
                'errors': billing_result.errors,
            },
        )

        self.subscription.refresh_from_db()
        print(
            "[TRIAL-FLOW] Final subscription state:",
            {
                'status': self.subscription.status,
                'is_trial': self.subscription.is_trial,
                'trial_started_at': self.subscription.trial_started_at,
                'trial_ends_at': self.subscription.trial_ends_at,
                'last_payment_date': self.subscription.last_payment_date,
                'next_payment_date': self.subscription.next_payment_date,
                'next_billing_date': self.subscription.next_billing_date,
                'end_date': self.subscription.end_date,
            },
        )

        self.assertEqual(billing_result.trial_due_found, 1)
        self.assertEqual(billing_result.trial_charged_successfully, 1)
        self.assertEqual(billing_result.trial_charge_failed, 0)

        self.assertEqual(self.subscription.status, CompanySubscription.SubscriptionStatus.ACTIVE)
        self.assertFalse(self.subscription.is_trial)
        self.assertIsNone(self.subscription.trial_started_at)
        self.assertIsNone(self.subscription.trial_ends_at)
        self.assertIsNotNone(self.subscription.last_payment_date)
        self.assertIsNotNone(self.subscription.next_payment_date)
        self.assertEqual(self.subscription.end_date, self.subscription.next_payment_date)

        first_trial_payment = PaymentTransaction.objects.filter(
            subscription=self.subscription,
            transaction_type=PaymentTransaction.TransactionType.FIRST_TRIAL_PAYMENT,
            status=PaymentTransaction.TransactionStatus.SUCCESS,
        ).first()
        self.assertIsNotNone(first_trial_payment)


class TrialBillingServiceTests(TestCase):
    """Validate trial expiry billing and renewal behavior."""

    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']

    def setUp(self):
        self.user = User.objects.create_user(
            username='trial-billing-employer',
            email='trial-billing@example.com',
            password='testpass123',
            role=User.Role.EMPLOYER,
        )
        self.company = Company.objects.create(
            owner_user=self.user,
            company_name='Trial Billing Co',
            registration_number='TRIALBILL123',
            business_email='billing@trial-billing.example.com',
        )
        self.paid_plan = SubscriptionPlan.objects.filter(
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            is_active=True,
        ).first()
        self.assertIsNotNone(self.paid_plan)

    def _prepare_subscription(self, **overrides):
        subscription, _ = CompanySubscription.objects.get_or_create(
            company=self.company,
            defaults={
                'plan': self.paid_plan,
                'status': CompanySubscription.SubscriptionStatus.ACTIVE,
            },
        )
        subscription.plan = overrides.pop('plan', self.paid_plan)
        for field, value in overrides.items():
            setattr(subscription, field, value)
        subscription.save()
        return subscription

    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    def test_process_expired_trial_success_activates_subscription(self, mock_charge):
        mock_charge.return_value = {
            'status': True,
            'data': {'status': 'success', 'gateway_response': 'Approved'},
        }
        now = timezone.now()
        subscription = self._prepare_subscription(
            status=CompanySubscription.SubscriptionStatus.TRIAL,
            is_trial=True,
            trial_started_at=now - timedelta(days=30),
            trial_ends_at=now - timedelta(minutes=1),
            authorization_code='AUTH_success_123',
            authorization_signature='SIG_success_123',
            paystack_customer_code='CUS_success_123',
            next_billing_date=now - timedelta(minutes=1),
        )

        result = process_trial_and_authorization_renewals()

        subscription.refresh_from_db()
        self.assertEqual(result.trial_due_found, 1)
        self.assertEqual(result.trial_charged_successfully, 1)
        self.assertEqual(subscription.status, CompanySubscription.SubscriptionStatus.ACTIVE)
        self.assertFalse(subscription.is_trial)
        self.assertIsNotNone(subscription.last_payment_date)
        self.assertIsNotNone(subscription.next_billing_date)

        self.assertTrue(
            PaymentTransaction.objects.filter(
                subscription=subscription,
                transaction_type=PaymentTransaction.TransactionType.FIRST_TRIAL_PAYMENT,
                status=PaymentTransaction.TransactionStatus.SUCCESS,
            ).exists()
        )
        self.assertTrue(
            SubscriptionHistory.objects.filter(
                subscription=subscription,
                change_type=SubscriptionHistory.ChangeType.RENEWED,
                metadata__event='first_trial_payment',
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.user,
                notification_type=Notification.NotificationType.TRIAL_EXPIRED,
                ref_id=subscription.id,
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.user,
                notification_type=Notification.NotificationType.TRIAL_PAYMENT_SUCCESS,
                ref_id=subscription.id,
            ).exists()
        )

    @override_settings(TRIAL_PAYMENT_RETRY_LIMIT=3, TRIAL_PAYMENT_RETRY_INTERVAL_HOURS=24)
    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    def test_process_expired_trial_failure_moves_to_payment_failed_with_retry(self, mock_charge):
        mock_charge.return_value = {
            'status': False,
            'message': 'Card declined',
        }
        now = timezone.now()
        subscription = self._prepare_subscription(
            status=CompanySubscription.SubscriptionStatus.TRIAL,
            is_trial=True,
            trial_started_at=now - timedelta(days=30),
            trial_ends_at=now - timedelta(minutes=1),
            authorization_code='AUTH_fail_123',
            authorization_signature='SIG_fail_123',
            paystack_customer_code='CUS_fail_123',
            next_billing_date=now - timedelta(minutes=1),
        )

        result = process_trial_and_authorization_renewals()

        subscription.refresh_from_db()
        self.assertEqual(result.trial_due_found, 1)
        self.assertEqual(result.trial_charge_failed, 1)
        self.assertEqual(subscription.status, CompanySubscription.SubscriptionStatus.PAYMENT_FAILED)
        self.assertEqual(subscription.trial_charge_retry_count, 1)
        self.assertIsNotNone(subscription.next_trial_charge_retry_at)

        failed_txn = PaymentTransaction.objects.filter(subscription=subscription).latest('id')
        self.assertEqual(failed_txn.status, PaymentTransaction.TransactionStatus.FAILED)
        self.assertEqual(failed_txn.transaction_type, PaymentTransaction.TransactionType.FAILED_PAYMENT)

        self.assertTrue(
            Notification.objects.filter(
                user=self.user,
                notification_type=Notification.NotificationType.TRIAL_PAYMENT_FAILED,
                ref_id=subscription.id,
            ).exists()
        )

    @override_settings(TRIAL_PAYMENT_RETRY_LIMIT=1, TRIAL_PAYMENT_RETRY_INTERVAL_HOURS=24)
    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    def test_process_expired_trial_failure_moves_to_attention_when_retry_exhausted(self, mock_charge):
        mock_charge.return_value = {
            'status': False,
            'message': 'Insufficient funds',
        }
        now = timezone.now()
        subscription = self._prepare_subscription(
            status=CompanySubscription.SubscriptionStatus.PAYMENT_FAILED,
            is_trial=True,
            trial_started_at=now - timedelta(days=30),
            trial_ends_at=now - timedelta(minutes=1),
            authorization_code='AUTH_attention_123',
            authorization_signature='SIG_attention_123',
            paystack_customer_code='CUS_attention_123',
            trial_charge_retry_count=0,
            next_trial_charge_retry_at=None,
            next_billing_date=now - timedelta(minutes=1),
        )

        result = process_trial_and_authorization_renewals()

        subscription.refresh_from_db()
        self.assertEqual(result.trial_charge_failed, 1)
        self.assertEqual(subscription.status, CompanySubscription.SubscriptionStatus.ATTENTION)
        self.assertEqual(subscription.trial_charge_retry_count, 1)
        self.assertIsNone(subscription.next_trial_charge_retry_at)

    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    def test_process_due_renewal_success(self, mock_charge):
        mock_charge.return_value = {
            'status': True,
            'data': {'status': 'success', 'gateway_response': 'Approved'},
        }
        now = timezone.now()
        subscription = self._prepare_subscription(
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
            is_trial=False,
            authorization_code='AUTH_renew_123',
            authorization_signature='SIG_renew_123',
            paystack_customer_code='CUS_renew_123',
            next_billing_date=now - timedelta(minutes=1),
            next_payment_date=now - timedelta(minutes=1),
        )

        result = process_trial_and_authorization_renewals()

        subscription.refresh_from_db()
        self.assertEqual(result.renewal_due_found, 1)
        self.assertEqual(result.renewals_charged_successfully, 1)
        self.assertEqual(subscription.status, CompanySubscription.SubscriptionStatus.ACTIVE)
        self.assertIsNotNone(subscription.last_payment_date)
        self.assertGreater(subscription.next_billing_date, now)

        self.assertTrue(
            PaymentTransaction.objects.filter(
                subscription=subscription,
                transaction_type=PaymentTransaction.TransactionType.RENEWAL,
                status=PaymentTransaction.TransactionStatus.SUCCESS,
            ).exists()
        )

    @patch('api.subscriptions.services.trial_billing.PaystackService.charge_saved_authorization')
    def test_cancelled_trial_is_not_processed_for_charge(self, mock_charge):
        now = timezone.now()
        self._prepare_subscription(
            status=CompanySubscription.SubscriptionStatus.CANCELLED,
            is_trial=True,
            trial_started_at=now - timedelta(days=20),
            trial_ends_at=now - timedelta(minutes=1),
            authorization_code='AUTH_cancel_123',
            authorization_signature='SIG_cancel_123',
            paystack_customer_code='CUS_cancel_123',
            next_billing_date=now - timedelta(minutes=1),
        )

        result = process_trial_and_authorization_renewals()

        self.assertEqual(result.trial_due_found, 0)
        mock_charge.assert_not_called()


class PaystackChannelFallbackTests(TestCase):
    """Ensure Paystack init retries without channels for channel validation errors."""

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_xxx', PAYSTACK_PUBLIC_KEY='pk_test_xxx')
    @patch('api.subscriptions.paystack.requests.post')
    def test_initialize_transaction_retries_without_channels(self, mock_post):
        from api.subscriptions.paystack import PaystackAPI
        from requests.exceptions import HTTPError

        first_response = Mock()
        first_response.status_code = 400
        first_response.text = json.dumps({
            'status': False,
            'message': 'No active channel to process transaction. Please contact merchant',
            'type': 'validation_error',
            'code': 'invalid_params',
        })
        first_response.raise_for_status.side_effect = HTTPError(response=first_response)

        second_response = Mock()
        second_response.raise_for_status.return_value = None
        second_response.json.return_value = {
            'status': True,
            'data': {
                'authorization_url': 'https://paystack.test/ok',
                'access_code': 'access_ok',
            },
        }

        mock_post.side_effect = [first_response, second_response]

        api = PaystackAPI()
        result = api.initialize_transaction(
            email='owner@example.com',
            amount_naira=Decimal('1.00'),
            reference='TRIAL-RETRY-REF',
            channels=['card'],
        )

        self.assertTrue(result['status'])
        self.assertEqual(mock_post.call_count, 2)

        first_payload = mock_post.call_args_list[0].kwargs['json']
        second_payload = mock_post.call_args_list[1].kwargs['json']
        self.assertIn('channels', first_payload)
        self.assertNotIn('channels', second_payload)


if __name__ == '__main__':
    import unittest
    unittest.main()