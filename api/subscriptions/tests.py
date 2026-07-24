"""
Example test cases for subscription system using fixtures.
Demonstrates how to use subscription_plans fixture in tests.
"""

from django.test import TestCase
from django.contrib.auth import get_user_model
from unittest.mock import patch
from rest_framework.test import APITestCase, APIClient
from rest_framework import status
from rest_framework.exceptions import ValidationError

from api.subscriptions.models import (
    SubscriptionPlan,
    CompanySubscription,
    PaymentTransaction
)
from api.subscriptions.serializers import AdminSubscriptionPlanSerializer
from api.companies.models import Company

User = get_user_model()


class SubscriptionPlanFixtureTestCase(TestCase):
    """Test case that uses the subscription plans fixture."""
    
    fixtures = ['api/subscriptions/fixtures/subscription_plans.json']
    
    def test_fixture_loads_all_plans(self):
        """Test that fixture loads exactly 9 subscription plans."""
        plans = SubscriptionPlan.objects.all()
        self.assertEqual(plans.count(), 9)
    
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
        """Test basic monthly plan details."""
        plan = SubscriptionPlan.objects.get(name='Basic Monthly')
        self.assertEqual(plan.plan_type, 'basic')
        self.assertEqual(plan.billing_interval, 'monthly')
        self.assertEqual(plan.max_employees, 10)
        self.assertEqual(str(plan.price), '5000.00')
        self.assertTrue(plan.is_active)
    
    def test_professional_monthly_plan(self):
        """Test professional monthly plan details."""
        plan = SubscriptionPlan.objects.get(name='Professional Monthly')
        self.assertEqual(plan.plan_type, 'professional')
        self.assertEqual(plan.billing_interval, 'monthly')
        self.assertEqual(plan.max_employees, 50)
        self.assertEqual(str(plan.price), '15000.00')
    
    def test_enterprise_annual_plan(self):
        """Test enterprise annual plan details."""
        plan = SubscriptionPlan.objects.get(name='Enterprise Annual')
        self.assertEqual(plan.plan_type, 'enterprise')
        self.assertEqual(plan.billing_interval, 'annual')
        self.assertEqual(plan.max_employees, 999999)
        self.assertEqual(str(plan.price), '540000.00')
    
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
            email='employer@test.com',
            password='testpass123'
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
    
    def test_get_available_plans(self):
        """Test getting list of available plans via API."""
        response = self.client.get('/api/subscriptions/employer/plans/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 9)

        first_plan = response.data[0]
        self.assertIn('promotional_subscriptions_taken', first_plan)
        self.assertIn('promotional_max_subscriptions', first_plan)
        self.assertIn('promotional_remaining_slots', first_plan)
        self.assertIn('promotional_limit_reached', first_plan)
    
    def test_get_plans_by_type(self):
        """Test getting plans grouped by type."""
        response = self.client.get('/api/subscriptions/employer/plans/by-type/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Should return 3 groups (basic, professional, enterprise)
        self.assertEqual(len(response.data), 3)
    
    def test_current_subscription_no_subscription(self):
        """Test getting current subscription when none exists."""
        response = self.client.get('/api/subscriptions/employer/subscription/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'inactive')
    
    def test_initialize_payment(self):
        """Test initializing payment for a plan."""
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
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access_code', response.data)
        self.assertIn('authorization_url', response.data)
        self.assertIn('reference', response.data)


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
            email='test@test.com',
            password='testpass'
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
        # 1. Company has no subscription initially
        self.assertFalse(hasattr(self.company, 'subscription'))
        
        # 2. Create subscription
        subscription = CompanySubscription.objects.create(
            company=self.company,
            plan=self.plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE
        )
        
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
        self.promotional = SubscriptionPlan.objects.create(
            name='Promotional Monthly',
            plan_type=SubscriptionPlan.PlanType.PROMOTIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description='Temporary all-access promotional plan',
            features=['All access'],
            max_employees=999999,
            price='1.00',
            paystack_plan_code='PLN_PROMOTIONAL_MONTHLY_TEST',
            is_active=True,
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


if __name__ == '__main__':
    import unittest
    unittest.main()