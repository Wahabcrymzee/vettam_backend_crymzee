"""
Serializers for subscription management in VettamHR.
Handles plan management, payment processing, and subscription lifecycle.
"""

from decimal import Decimal
import logging
from django.db import transaction
from rest_framework import serializers
from django.contrib.auth import get_user_model

from api.core.utils import DotsValidationError
from api.subscriptions.models import (
    SubscriptionPlan,
    CompanySubscription, 
    PaymentTransaction,
    SubscriptionHistory
)
from api.subscriptions.paystack import PaystackService

User = get_user_model()
logger = logging.getLogger(__name__)


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    """
    Serializer for subscription plans.
    Used for displaying plan information to employers and admins.
    """
    display_price = serializers.ReadOnlyField()
    plan_type_display = serializers.CharField(source='get_plan_type_display', read_only=True)
    billing_interval_display = serializers.CharField(source='get_billing_interval_display', read_only=True)
    promotional_subscriptions_taken = serializers.SerializerMethodField()
    promotional_max_subscriptions = serializers.SerializerMethodField()
    promotional_remaining_slots = serializers.SerializerMethodField()
    promotional_limit_reached = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()
    
    class Meta:
        model = SubscriptionPlan
        fields = [
            'id', 'name', 'plan_type', 'plan_type_display',
            'billing_interval', 'billing_interval_display',
            'description', 'features', 'capabilities', 'max_employees', 
            'price', 'display_price', 'is_active', 
            'promotional_subscriptions_taken', 'promotional_max_subscriptions',
            'promotional_remaining_slots', 'promotional_limit_reached',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def _promo_stats(self):
        stats = self.context.get('promotional_stats')
        if stats is None:
            taken = SubscriptionPlan.get_promotional_taken_count()
            limit = SubscriptionPlan.get_promotional_limit()
            remaining = max(limit - taken, 0)
            stats = {
                'taken': taken,
                'limit': limit,
                'remaining': remaining,
                'reached': taken >= limit,
            }
        return stats

    def get_promotional_subscriptions_taken(self, obj):
        return self._promo_stats()['taken']

    def get_promotional_max_subscriptions(self, obj):
        return self._promo_stats()['limit']

    def get_promotional_remaining_slots(self, obj):
        return self._promo_stats()['remaining']

    def get_promotional_limit_reached(self, obj):
        return self._promo_stats()['reached']
    
    def get_capabilities(self, obj):
        """
        Return a dictionary mapping feature names to boolean True.
        This allows the frontend to easily check capabilities.
        Example: {'employment_history_tracking': True, 'performance_reviews': True}
        """
        return obj.get_enabled_features()


class AdminSubscriptionPlanSerializer(serializers.ModelSerializer):
    """
    Admin serializer for subscription plans with additional fields.
    Allows super admin to manage plan details and Paystack integration.
    """
    display_price = serializers.ReadOnlyField()
    plan_type_display = serializers.CharField(source='get_plan_type_display', read_only=True)
    billing_interval_display = serializers.CharField(source='get_billing_interval_display', read_only=True)
    promotional_subscriptions_taken = serializers.SerializerMethodField()
    promotional_max_subscriptions = serializers.SerializerMethodField()
    promotional_remaining_slots = serializers.SerializerMethodField()
    promotional_limit_reached = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()
    
    class Meta:
        model = SubscriptionPlan
        fields = [
            'id', 'name', 'plan_type', 'plan_type_display', 'billing_interval', 'billing_interval_display',
            'description', 'features', 'capabilities', 'max_employees', 
            'price', 'display_price', 'paystack_plan_code',
            'promotional_subscriptions_taken', 'promotional_max_subscriptions',
            'promotional_remaining_slots', 'promotional_limit_reached',
            'is_active', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'paystack_plan_code']

    def _promo_stats(self):
        stats = self.context.get('promotional_stats')
        if stats is None:
            taken = SubscriptionPlan.get_promotional_taken_count()
            limit = SubscriptionPlan.get_promotional_limit()
            remaining = max(limit - taken, 0)
            stats = {
                'taken': taken,
                'limit': limit,
                'remaining': remaining,
                'reached': taken >= limit,
            }
        return stats

    def get_promotional_subscriptions_taken(self, obj):
        return self._promo_stats()['taken']

    def get_promotional_max_subscriptions(self, obj):
        return self._promo_stats()['limit']

    def get_promotional_remaining_slots(self, obj):
        return self._promo_stats()['remaining']

    def get_promotional_limit_reached(self, obj):
        return self._promo_stats()['reached']
    
    def get_capabilities(self, obj):
        """
        Return a dictionary mapping feature names to boolean True.
        This allows the admin to easily see and manage capabilities.
        Example: {'employment_history_tracking': True, 'performance_reviews': True}
        """
        return obj.get_enabled_features()
    
    def validate_price(self, value):
        """Validate that price is positive"""
        if value <= 0:
            raise serializers.ValidationError("Price must be greater than zero")
        return value
    
    def validate_max_employees(self, value):
        """Validate employee limit"""
        if value <= 0:
            raise serializers.ValidationError("Maximum employees must be greater than zero")
        return value
    
    def validate_features(self, value):
        """Validate features is a list"""
        if not isinstance(value, list):
            raise serializers.ValidationError("Features must be a list")
        if len(value) == 0:
            raise serializers.ValidationError("At least one feature must be added")
        return value
    
    def validate_name(self, value):
        """Validate plan name is not empty"""
        if not value or not value.strip():
            raise serializers.ValidationError("Plan name cannot be empty")
        return value.strip()
    
    def validate_description(self, value):
        """Validate description is not empty"""
        if not value or not value.strip():
            raise serializers.ValidationError("Plan description cannot be empty")
        return value.strip()

    def update(self, instance, validated_data):
        """Override update to log changes and keep Paystack plan in sync."""
        changes = {}
        
        # Track what changed
        for field, value in validated_data.items():
            old_value = getattr(instance, field, None)
            if old_value != value:
                changes[field] = {
                    'old': str(old_value),
                    'new': str(value)
                }
        
        # Store changes in context for logging
        if hasattr(self, 'context') and 'request' in self.context:
            self.context['changes'] = changes

        with transaction.atomic():
            updated_instance = super().update(instance, validated_data)

            # Keep Paystack in sync only when fields mirrored there are changed.
            sync_fields = {'name', 'price', 'billing_interval', 'description'}
            changed_sync_fields = {
                field: changes[field]
                for field in sync_fields
                if field in changes
            }
            requires_sync = bool(changed_sync_fields)
            if requires_sync:
                paystack_service = PaystackService()
                paystack_response = paystack_service.update_plan_from_local(
                    updated_instance,
                    changed_fields=changed_sync_fields,
                )

                if not paystack_response.get('status'):
                    error_message = paystack_response.get('details') or paystack_response.get(
                        'message',
                        'Failed to update plan on Paystack',
                    )
                    logger.warning(
                        "Paystack plan update failed for local plan id=%s code=%s: %s",
                        updated_instance.id,
                        updated_instance.paystack_plan_code,
                        error_message,
                    )
                    raise serializers.ValidationError({
                        'paystack': [
                            f'Plan update was rolled back because Paystack sync failed: {error_message}'
                        ]
                    })

        return updated_instance


class CompanySubscriptionSerializer(serializers.ModelSerializer):
    """
    Serializer for company subscriptions.
    Shows current subscription status and plan details.
    """
    plan = SubscriptionPlanSerializer(read_only=True)
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    is_active = serializers.ReadOnlyField()
    days_until_renewal = serializers.SerializerMethodField()
    trial_days_remaining = serializers.SerializerMethodField()
    employee_usage = serializers.SerializerMethodField()
    pending_downgrade = serializers.SerializerMethodField()
    has_pending_downgrade = serializers.ReadOnlyField()
    capabilities = serializers.SerializerMethodField()
    
    class Meta:
        model = CompanySubscription
        fields = [
            'id', 'company_name', 'plan', 'status', 'status_display',
            'is_active', 'is_trial', 'is_user_before_trialed', 'trial_started_at', 'trial_ends_at',
            'trial_days_remaining', 'start_date', 'end_date',
            'next_payment_date', 'next_billing_date', 'last_payment_date',
            'current_employee_count', 'days_until_renewal', 'employee_usage',
            'pending_downgrade', 'has_pending_downgrade', 'capabilities', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'company_name', 'plan', 'status', 'is_active',
            'is_trial', 'is_user_before_trialed', 'trial_started_at', 'trial_ends_at', 'trial_days_remaining',
            'start_date', 'end_date', 'next_payment_date', 'next_billing_date', 'last_payment_date',
            'created_at', 'updated_at'
        ]
    
    def get_days_until_renewal(self, obj):
        """Calculate days until next payment"""
        if not obj.next_payment_date:
            return None
        
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        if obj.next_payment_date > now:
            delta = obj.next_payment_date - now
            return delta.days
        return 0
    
    def get_employee_usage(self, obj):
        """Get employee usage statistics"""
        if not obj.plan or obj.plan.max_employees == 0:
            return None
        
        return {
            'current': obj.current_employee_count,
            'maximum': obj.plan.max_employees,
            'percentage': round((obj.current_employee_count / obj.plan.max_employees) * 100, 1),
            'remaining': obj.plan.max_employees - obj.current_employee_count,
            'over_limit': obj.is_over_employee_limit()
        }

    def get_trial_days_remaining(self, obj):
        return obj.trial_days_remaining()
    
    def get_pending_downgrade(self, obj):
        """Get pending downgrade information"""
        if not obj.has_pending_downgrade():
            return None
        
        from django.utils import timezone
        
        days_until_downgrade = None
        if obj.scheduled_downgrade_date:
            delta = obj.scheduled_downgrade_date - timezone.now()
            days_until_downgrade = max(0, delta.days)
        
        return {
            'target_plan': SubscriptionPlanSerializer(obj.pending_downgrade_plan).data,
            'scheduled_date': obj.scheduled_downgrade_date,
            'days_until_downgrade': days_until_downgrade
        }
    
    def get_capabilities(self, obj):
        """
        Return available capabilities for this subscription.
        Maps feature names to boolean True if available.
        This helps frontend show what the company can access.
        """
        if not obj.plan:
            return {}
        return obj.plan.get_enabled_features()


class PaymentTransactionSerializer(serializers.ModelSerializer):
    """
    Serializer for payment transactions.
    Shows transaction history and status.
    """
    company_name = serializers.CharField(source='company.company_name', read_only=True)
    plan_name = serializers.CharField(source='plan.name', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    transaction_type_display = serializers.CharField(source='get_transaction_type_display', read_only=True)
    display_amount = serializers.ReadOnlyField()
    initiated_by_name = serializers.SerializerMethodField()
    
    class Meta:
        model = PaymentTransaction
        fields = [
            'id', 'reference', 'company_name', 'plan_name',
            'amount', 'display_amount', 'status', 'status_display',
            'transaction_type', 'transaction_type_display',
            'initiated_by_name', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'reference', 'company_name', 'plan_name',
            'amount', 'status', 'transaction_type', 'created_at', 'updated_at'
        ]
    
    def get_initiated_by_name(self, obj):
        """Get name of user who initiated transaction"""
        if obj.initiated_by:
            return f"{obj.initiated_by.first_name} {obj.initiated_by.last_name}".strip()
        return None


class InitializePaymentSerializer(serializers.Serializer):
    """
    Serializer for initializing subscription payments.
    Used when employers want to start a new subscription.
    """
    plan_id = serializers.IntegerField()
    callback_url = serializers.URLField(required=False)
    
    def validate_plan_id(self, value):
        """Validate that plan exists and is active"""
        try:
            plan = SubscriptionPlan.objects.get(id=value, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise serializers.ValidationError("Invalid or inactive plan selected")
        return value


class VerifyPaymentSerializer(serializers.Serializer):
    """
    Serializer for verifying payment transactions.
    Used after payment completion to verify with Paystack.
    """
    reference = serializers.CharField(max_length=200)
    
    def validate_reference(self, value):
        """Validate that transaction reference exists"""
        try:
            PaymentTransaction.objects.get(reference=value)
        except PaymentTransaction.DoesNotExist:
            raise serializers.ValidationError("Invalid transaction reference")
        return value


class SubscriptionUpgradeSerializer(serializers.Serializer):
    """
    Serializer for subscription upgrades/downgrades.
    """
    new_plan_id = serializers.IntegerField()
    callback_url = serializers.URLField(required=False)
    
    def validate_new_plan_id(self, value):
        """Validate new plan exists and is active"""
        try:
            plan = SubscriptionPlan.objects.get(id=value, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise serializers.ValidationError("Invalid or inactive plan selected")
        return value
    
    def validate(self, data):
        """Validate that new plan is different from current"""
        request = self.context.get('request')
        if request and hasattr(request.user, 'company'):
            company = request.user.company
            if hasattr(company, 'subscription') and company.subscription.plan:
                if company.subscription.plan.id == data['new_plan_id']:
                    raise serializers.ValidationError("Cannot upgrade to the same plan")
        return data


class CancelSubscriptionSerializer(serializers.Serializer):
    """
    Serializer for subscription cancellation.
    """
    reason = serializers.CharField(max_length=500, required=False)
    cancel_immediately = serializers.BooleanField(default=False)


class SubscriptionHistorySerializer(serializers.ModelSerializer):
    """
    Serializer for subscription history entries.
    Shows audit trail of subscription changes.
    """
    change_type_display = serializers.CharField(source='get_change_type_display', read_only=True)
    previous_plan_name = serializers.CharField(source='previous_plan.name', read_only=True)
    new_plan_name = serializers.CharField(source='new_plan.name', read_only=True)
    changed_by_name = serializers.SerializerMethodField()
    transaction_reference = serializers.CharField(source='transaction.reference', read_only=True)
    
    class Meta:
        model = SubscriptionHistory
        fields = [
            'id', 'change_type', 'change_type_display',
            'previous_plan_name', 'new_plan_name', 
            'changed_by_name', 'reason', 'transaction_reference',
            'created_at'
        ]
        read_only_fields = ['id', 'created_at']
    
    def get_changed_by_name(self, obj):
        """Get name of user who made the change"""
        if obj.changed_by:
            return f"{obj.changed_by.first_name} {obj.changed_by.last_name}".strip()
        return "System"


class SubscriptionPlanComparison(serializers.Serializer):
    """
    Serializer for comparing subscription plans.
    Used to show upgrade/downgrade options.
    """
    current_plan = SubscriptionPlanSerializer(read_only=True)
    available_plans = SubscriptionPlanSerializer(many=True, read_only=True)
    upgrade_options = SubscriptionPlanSerializer(many=True, read_only=True)
    downgrade_options = SubscriptionPlanSerializer(many=True, read_only=True)


class EmployerRegistrationPlanSerializer(serializers.Serializer):
    """
    Serializer for showing plans during employer registration.
    Groups plans by type and billing interval.
    """
    plan_type = serializers.CharField()
    plans = serializers.SerializerMethodField()
    
    def get_plans(self, obj):
        """Group plans by billing interval"""
        plans_by_interval = {}
        for plan in obj.get('plans', []):
            interval = plan.billing_interval
            if interval not in plans_by_interval:
                plans_by_interval[interval] = []
            plans_by_interval[interval].append(SubscriptionPlanSerializer(plan).data)
        return plans_by_interval


class CompanySubscriptionStatsSerializer(serializers.Serializer):
    """
    Serializer for company subscription statistics.
    Used in admin dashboard.
    """
    total_subscriptions = serializers.IntegerField()
    active_subscriptions = serializers.IntegerField()
    cancelled_subscriptions = serializers.IntegerField()
    total_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    monthly_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    plan_distribution = serializers.DictField()
    billing_interval_distribution = serializers.DictField()


class PaymentWebhookSerializer(serializers.Serializer):
    """
    Serializer for processing Paystack webhooks.
    Validates webhook payload structure.
    """
    event = serializers.CharField()
    data = serializers.DictField()
    
    def validate_event(self, value):
        """Validate webhook event type"""
        allowed_events = [
            'charge.success',
            'subscription.create',
            'subscription.disable',
            'invoice.payment_failed',
            'invoice.update'
        ]
        
        if value not in allowed_events:
            raise serializers.ValidationError(f"Unsupported webhook event: {value}")
        return value