"""
Comprehensive tests for plan-based feature access control system.
Tests the Option A implementation: using features JSON field for capability management.
"""

from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase, APIClient
from rest_framework import status

from api.subscriptions.models import SubscriptionPlan, CompanySubscription
from api.companies.models import Company
from api.core.permission import HasPlanFeature

User = get_user_model()


class PlanFeatureAccessTestCase(TestCase):
    """Test the has_feature() method on SubscriptionPlan."""
    
    def setUp(self):
        """Set up test plans with features."""
        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Plan",
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Basic plan",
            features=["basic_profiles", "basic_reporting", "email_support", "mobile_app_access"],
            max_employees=10,
            price=5000,
            paystack_plan_code="PLN_basic_monthly_test",
            is_active=True,
        )
        
        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "advanced_profiles",
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_test",
            is_active=True,
        )
        
        self.enterprise_plan = SubscriptionPlan.objects.create(
            name="Enterprise Plan",
            plan_type=SubscriptionPlan.PlanType.ENTERPRISE,
            billing_interval=SubscriptionPlan.BillingInterval.ANNUAL,
            description="Enterprise plan",
            features=[
                "advanced_profiles",
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=999999,
            price=150000,
            paystack_plan_code="PLN_enterprise_annual_test",
            is_active=True,
        )
    
    def test_plan_has_feature_returns_true_for_existing_feature(self):
        """Test that has_feature returns True for features in the plan."""
        self.assertTrue(self.basic_plan.has_feature("basic_profiles"))
        self.assertTrue(self.basic_plan.has_feature("email_support"))
        self.assertTrue(self.professional_plan.has_feature("employment_history_tracking"))
        self.assertTrue(self.professional_plan.has_feature("performance_reviews"))
    
    def test_plan_has_feature_returns_false_for_missing_feature(self):
        """Test that has_feature returns False for features not in the plan."""
        self.assertFalse(self.basic_plan.has_feature("employment_history_tracking"))
        self.assertFalse(self.basic_plan.has_feature("performance_reviews"))
        self.assertFalse(self.basic_plan.has_feature("chat_communication"))

    def test_plan_has_feature_accepts_human_readable_feature_labels(self):
        """Test feature matching works for legacy display labels stored in the database."""
        enterprise_display_plan = SubscriptionPlan.objects.create(
            name="Enterprise Display Plan",
            plan_type=SubscriptionPlan.PlanType.ENTERPRISE,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Enterprise plan with display labels",
            features=[
                "Unlimited employees",
                "Advanced employee profiles",
                "Employment history tracking",
            ],
            max_employees=999999,
            price=25000,
            paystack_plan_code="PLN_enterprise_display_test",
            is_active=True,
        )

        self.assertTrue(enterprise_display_plan.has_feature("employment_history_tracking"))
        self.assertTrue(enterprise_display_plan.has_feature("Employment history tracking"))
        self.assertTrue(enterprise_display_plan.has_feature("advanced_profiles"))
    
    def test_get_enabled_features_returns_capability_dict(self):
        """Test that get_enabled_features returns a dict with all enabled features."""
        basic_caps = self.basic_plan.get_enabled_features()
        
        self.assertEqual(basic_caps["basic_profiles"], True)
        self.assertEqual(basic_caps["email_support"], True)
        self.assertNotIn("employment_history_tracking", basic_caps)
        
        pro_caps = self.professional_plan.get_enabled_features()
        self.assertEqual(pro_caps["employment_history_tracking"], True)
        self.assertEqual(pro_caps["performance_reviews"], True)
    
    def test_get_enabled_features_returns_empty_dict_for_no_features(self):
        """Test that get_enabled_features returns empty dict if no features."""
        plan_without_features = SubscriptionPlan.objects.create(
            name="Empty Plan",
            plan_type=SubscriptionPlan.PlanType.FREE,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="No features",
            features=[],
            max_employees=0,
            price=0,
            paystack_plan_code="PLN_free_test",
            is_active=True,
        )
        
        caps = plan_without_features.get_enabled_features()
        self.assertEqual(caps, {})

    def test_get_enabled_features_normalizes_human_readable_labels(self):
        """Test capabilities output uses stable machine keys even for display labels."""
        display_plan = SubscriptionPlan.objects.create(
            name="Display Feature Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.SEMI_ANNUAL,
            description="Professional plan",
            features=["Employment history tracking", "Advanced employee profiles"],
            max_employees=100,
            price=20000,
            paystack_plan_code="PLN_display_caps_test",
            is_active=True,
        )

        caps = display_plan.get_enabled_features()
        self.assertEqual(caps["employment_history_tracking"], True)
        self.assertEqual(caps["advanced_profiles"], True)


class CompanySubscriptionFeatureAccessTestCase(TestCase):
    """Test the has_access() method on CompanySubscription."""
    
    def setUp(self):
        """Set up test data."""
        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Plan",
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Basic plan",
            features=["basic_profiles", "basic_reporting", "email_support", "mobile_app_access"],
            max_employees=10,
            price=5000,
            paystack_plan_code="PLN_basic_monthly_test",
            is_active=True,
        )
        
        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "advanced_profiles",
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_test",
            is_active=True,
        )
        
        # Create owner user
        self.owner_user = User.objects.create_user(
            username="owner@company.com_employer",
            email="owner@company.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        self.company = Company.objects.create(
            company_name="Test Company",
            registration_number="REG001",
            business_email="test@company.com",
            owner_user=self.owner_user,
            state="Lagos",
            country="NG",
        )
        
        self.basic_subscription = CompanySubscription.objects.create(
            company=self.company,
            plan=self.basic_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
    
    def test_subscription_has_access_returns_true_for_available_feature(self):
        """Test that has_access returns True for features in the plan."""
        self.assertTrue(self.basic_subscription.has_access("basic_profiles"))
        self.assertTrue(self.basic_subscription.has_access("email_support"))
    
    def test_subscription_has_access_returns_false_for_unavailable_feature(self):
        """Test that has_access returns False for features not in the plan."""
        self.assertFalse(self.basic_subscription.has_access("employment_history_tracking"))
        self.assertFalse(self.basic_subscription.has_access("performance_reviews"))
    
    def test_subscription_has_access_returns_false_if_no_plan(self):
        """Test that has_access returns False if subscription has no plan."""
        no_sub_user = User.objects.create_user(
            username="nosub@company.com_employer",
            email="nosub@company.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        no_plan_subscription = CompanySubscription.objects.create(
            company=Company.objects.create(
                company_name="No Plan Company",
                registration_number="NOPLN001",
                business_email="noplan@company.com",
                owner_user=no_sub_user,
                country="NG",
                state="Lagos",
            ),
            plan=None,
            status=CompanySubscription.SubscriptionStatus.INACTIVE,
        )
        
        self.assertFalse(no_plan_subscription.has_access("any_feature"))
    
    def test_upgrade_plan_grants_new_features(self):
        """Test that upgrading to a better plan grants new features."""
        # Initially on basic plan
        self.assertFalse(self.basic_subscription.has_access("employment_history_tracking"))
        
        # Upgrade to professional plan
        self.basic_subscription.plan = self.professional_plan
        self.basic_subscription.save()
        self.basic_subscription.refresh_from_db()
        
        # Now should have access
        self.assertTrue(self.basic_subscription.has_access("employment_history_tracking"))
        self.assertTrue(self.basic_subscription.has_access("performance_reviews"))


class HasPlanFeaturePermissionTestCase(APITestCase):
    """Test the HasPlanFeature permission class."""
    
    def setUp(self):
        """Set up test data."""
        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Plan",
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Basic plan",
            features=["basic_profiles", "email_support", "mobile_app_access"],
            max_employees=10,
            price=5000,
            paystack_plan_code="PLN_basic_monthly_test",
            is_active=True,
        )
        
        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_test",
            is_active=True,
        )
        
        self.employer_user_basic = User.objects.create_user(
            username="employer_basic@test.com_employer",
            email="employer_basic@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        self.employer_user_pro = User.objects.create_user(
            username="employer_pro@test.com_employer",
            email="employer_pro@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        self.basic_company = Company.objects.create(
            company_name="Basic Company",
            registration_number="BASIC001",
            business_email="basic@company.com",
            owner_user=self.employer_user_basic,
            country="NG",
            state="Lagos",
        )
        
        self.pro_company = Company.objects.create(
            company_name="Pro Company",
            registration_number="PRO001",
            business_email="pro@company.com",
            owner_user=self.employer_user_pro,
            country="NG",
            state="Lagos",
        )
        
        self.basic_subscription = CompanySubscription.objects.create(
            company=self.basic_company,
            plan=self.basic_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        
        self.pro_subscription = CompanySubscription.objects.create(
            company=self.pro_company,
            plan=self.professional_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        
        self.client = APIClient()
    
    def test_permission_grants_access_for_available_feature(self):
        """Test that permission is granted when user has the feature."""
        permission = HasPlanFeature("employment_history_tracking")
        
        # Mock request for professional user
        from unittest.mock import Mock
        mock_request = Mock()
        mock_request.user = self.employer_user_pro
        
        # Attach company to user
        self.employer_user_pro.company = self.pro_company
        
        result = permission.has_permission(mock_request, Mock())
        self.assertTrue(result)
    
    def test_permission_denies_access_for_unavailable_feature(self):
        """Test that permission is denied when user doesn't have the feature."""
        permission = HasPlanFeature("employment_history_tracking")
        
        from unittest.mock import Mock
        mock_request = Mock()
        mock_request.user = self.employer_user_basic
        self.employer_user_basic.company = self.basic_company
        
        result = permission.has_permission(mock_request, Mock())
        self.assertFalse(result)
    
    def test_permission_denies_access_if_no_subscription(self):
        """Test that permission is denied if user has no subscription."""
        permission = HasPlanFeature("employment_history_tracking")
        
        from unittest.mock import Mock
        no_sub_user = User.objects.create_user(
            username="nosub@test.com_employer",
            email="nosub@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        no_sub_company = Company.objects.create(
            company_name="No Sub Company",
            registration_number="NOSUB001",
            business_email="nosub@company.com",
            owner_user=no_sub_user,
            country="NG",
            state="Lagos",
        )
        
        mock_request = Mock()
        mock_request.user = no_sub_user
        no_sub_user.company = no_sub_company
        
        result = permission.has_permission(mock_request, Mock())
        self.assertFalse(result)
    
    def test_permission_denies_access_if_unauthenticated(self):
        """Test that permission is denied for unauthenticated users."""
        permission = HasPlanFeature("employment_history_tracking")
        
        from unittest.mock import Mock
        mock_request = Mock()
        mock_request.user = Mock(is_authenticated=False)
        
        result = permission.has_permission(mock_request, Mock())
        self.assertFalse(result)


class SubscriptionSerializerFeatureAccessTestCase(APITestCase):
    """Test that serializers properly expose capabilities."""
    
    def setUp(self):
        """Set up test data."""
        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_test",
            is_active=True,
        )
    
    def test_subscription_plan_serializer_includes_capabilities(self):
        """Test that plan serializer includes capabilities field."""
        from api.subscriptions.serializers import SubscriptionPlanSerializer
        
        serializer = SubscriptionPlanSerializer(self.professional_plan)
        data = serializer.data
        
        self.assertIn("capabilities", data)
        self.assertEqual(data["capabilities"]["employment_history_tracking"], True)
        self.assertEqual(data["capabilities"]["performance_reviews"], True)
        self.assertEqual(data["capabilities"]["dispute_management"], True)
    
    def test_admin_subscription_plan_serializer_includes_capabilities(self):
        """Test that admin plan serializer includes capabilities field."""
        from api.subscriptions.serializers import AdminSubscriptionPlanSerializer
        
        serializer = AdminSubscriptionPlanSerializer(self.professional_plan)
        data = serializer.data
        
        self.assertIn("capabilities", data)
        self.assertEqual(data["capabilities"]["employment_history_tracking"], True)
        self.assertEqual(data["capabilities"]["performance_reviews"], True)
    
    def test_company_subscription_serializer_includes_capabilities(self):
        """Test that company subscription serializer includes capabilities."""
        from api.subscriptions.serializers import CompanySubscriptionSerializer
        
        test_user = User.objects.create_user(
            username="testcomp@test.com_employer",
            email="testcomp@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        company = Company.objects.create(
            company_name="Test Company",
            registration_number="TEST001",
            business_email="test@company.com",
            owner_user=test_user,
            country="NG",
            state="Lagos",
        )
        
        subscription = CompanySubscription.objects.create(
            company=company,
            plan=self.professional_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        
        serializer = CompanySubscriptionSerializer(subscription)
        data = serializer.data
        
        self.assertIn("capabilities", data)
        self.assertEqual(data["capabilities"]["employment_history_tracking"], True)
        self.assertEqual(data["capabilities"]["performance_reviews"], True)


class EmploymentHistoryFeatureGatingTestCase(APITestCase):
    """Test that employment history endpoint is properly gated by feature access."""
    
    def setUp(self):
        """Set up test data."""
        self.basic_plan = SubscriptionPlan.objects.create(
            name="Basic Plan",
            plan_type=SubscriptionPlan.PlanType.BASIC,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Basic plan",
            features=["basic_profiles", "email_support", "mobile_app_access"],
            max_employees=10,
            price=5000,
            paystack_plan_code="PLN_basic_monthly_test",
            is_active=True,
        )
        
        self.professional_plan = SubscriptionPlan.objects.create(
            name="Professional Plan",
            plan_type=SubscriptionPlan.PlanType.PROFESSIONAL,
            billing_interval=SubscriptionPlan.BillingInterval.MONTHLY,
            description="Professional plan",
            features=[
                "employment_history_tracking",
                "performance_reviews",
                "dispute_management",
                "chat_communication",
                "mobile_app_access",
            ],
            max_employees=50,
            price=15000,
            paystack_plan_code="PLN_pro_monthly_test",
            is_active=True,
        )
        
        self.employee_user_basic = User.objects.create_user(
            username="employee_basic@test.com_employee",
            email="employee_basic@test.com",
            password="testpass123",
            role=User.Role.EMPLOYEE,
        )
        
        self.employee_user_pro = User.objects.create_user(
            username="employee_pro@test.com_employee",
            email="employee_pro@test.com",
            password="testpass123",
            role=User.Role.EMPLOYEE,
        )
        
        # Create employer users for company ownership
        self.employer_user_basic = User.objects.create_user(
            username="employer_basic@test.com_employer",
            email="employer_basic@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        self.employer_user_pro = User.objects.create_user(
            username="employer_pro@test.com_employer",
            email="employer_pro@test.com",
            password="testpass123",
            role=User.Role.EMPLOYER,
        )
        
        # Create employee profiles
        from api.employees.models import EmployeeProfile
        
        self.basic_company = Company.objects.create(
            company_name="Basic Company",
            registration_number="EMPL_BASIC001",
            business_email="basic@company.com",
            owner_user=self.employer_user_basic,
            country="NG",
            state="Lagos",
        )
        
        self.pro_company = Company.objects.create(
            company_name="Pro Company",
            registration_number="PRO001",
            business_email="pro@company.com",
            owner_user=self.employer_user_pro,
            country="NG",
            state="Lagos",
        )
        
        self.basic_employee = EmployeeProfile.objects.create(
            user=self.employee_user_basic,
            first_name="Basic",
            last_name="Employee",
            nin_number="12345678901",
        )
        
        self.pro_employee = EmployeeProfile.objects.create(
            user=self.employee_user_pro,
            first_name="Pro",
            last_name="Employee",
            nin_number="12345678902",
        )
        
        self.basic_subscription = CompanySubscription.objects.create(
            company=self.basic_company,
            plan=self.basic_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        
        self.pro_subscription = CompanySubscription.objects.create(
            company=self.pro_company,
            plan=self.professional_plan,
            status=CompanySubscription.SubscriptionStatus.ACTIVE,
        )
        
        # Create employment records to link employees to companies
        from api.employment.models import EmploymentRecord
        from datetime import date, timedelta
        
        self.basic_employment = EmploymentRecord.objects.create(
            employee=self.basic_employee,
            company=self.basic_company,
            department="Engineering",
            designation="Developer",
            employment_type=EmploymentRecord.EmploymentType.FULL_TIME,
            start_date=date.today() - timedelta(days=365),
            status=EmploymentRecord.Status.ACTIVE,
        )
        
        self.pro_employment = EmploymentRecord.objects.create(
            employee=self.pro_employee,
            company=self.pro_company,
            department="Engineering",
            designation="Developer",
            employment_type=EmploymentRecord.EmploymentType.FULL_TIME,
            start_date=date.today() - timedelta(days=365),
            status=EmploymentRecord.Status.ACTIVE,
        )
        
        self.client = APIClient()
    
    def test_employment_history_denied_for_basic_plan(self):
        """Test that employment history endpoint rejects basic plan users."""
        self.client.force_authenticate(user=self.employee_user_basic)
        response = self.client.get("/api/employee/work-history/")
        
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("employment_history_tracking", response.data.get("feature", ""))
    
    def test_employment_history_allowed_for_professional_plan(self):
        """Test that employment history endpoint allows professional plan users."""
        self.client.force_authenticate(user=self.employee_user_pro)
        response = self.client.get("/api/employee/work-history/")
        
        # Should succeed or at least not return a feature-restriction error
        self.assertNotEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        if response.status_code == status.HTTP_403_FORBIDDEN:
            # Only fail if it's the feature restriction error
            self.assertNotIn("employment_history_tracking", response.data.get("feature", ""))
