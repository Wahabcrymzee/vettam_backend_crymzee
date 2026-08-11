from datetime import timedelta
from decimal import Decimal
import re

from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _
from django.contrib.auth import get_user_model

from api.core.models import BaseModel, CharFieldSizes, DecimalSizes

User = get_user_model()


class SubscriptionPlan(BaseModel):
    """
    Subscription plans that can be purchased by companies.
    Basic, Professional, Enterprise with different billing intervals.
    """
    
    class PlanType(models.TextChoices):
        PROMOTIONAL = "promotional", _("Promotional")
        FREE = "free", _("Free")
        BASIC = "basic", _("Basic")
        PROFESSIONAL = "professional", _("Professional") 
        ENTERPRISE = "enterprise", _("Enterprise")
    
    class BillingInterval(models.TextChoices):
        MONTHLY = "monthly", _("Monthly")
        SEMI_ANNUAL = "semi_annual", _("6-Month")
        ANNUAL = "annual", _("Annual")
    
    # Plan identification
    name = models.CharField(max_length=CharFieldSizes.MEDIUM)  # e.g. "Basic Plan"
    plan_type = models.CharField(max_length=CharFieldSizes.MEDIUM, choices=PlanType.choices)
    billing_interval = models.CharField(max_length=CharFieldSizes.MEDIUM, choices=BillingInterval.choices)
    
    # Plan details
    description = models.TextField(blank=True)
    features = models.JSONField(default=list, help_text="List of features included in this plan")
    max_employees = models.PositiveIntegerField(help_text="Maximum number of employees allowed")
    
    # Pricing
    price = models.DecimalField(
        max_digits=DecimalSizes.Price.MAX_DIGITS, 
        decimal_places=DecimalSizes.Price.DECIMAL_PLACES,
        help_text="Price in Naira"
    )
    
    # Paystack integration
    paystack_plan_code = models.CharField(
        max_length=CharFieldSizes.MEDIUM, 
        unique=True,
        help_text="Paystack plan code (e.g., PLN_xxxxxxxxxxxx)"
    )
    
    # Status
    is_active = models.BooleanField(default=True)
    
    class Meta:
        db_table = "subscription_plans"
        ordering = ["plan_type", "billing_interval"]
        unique_together = [["plan_type", "billing_interval"]]
    
    def __str__(self):
        return f"{self.name} - {self.get_billing_interval_display()}"
    
    @property
    def display_price(self):
        """Format price for display"""
        return f"₦{self.price:,.2f}"

    @classmethod
    def get_promotional_limit(cls):
        """Maximum number of unique companies allowed to claim promotional plans."""
        return int(getattr(settings, "PROMOTIONAL_PLAN_MAX_SUBSCRIPTIONS", 30))

    @classmethod
    def get_promotional_taken_count(cls):
        """Count unique companies that have successfully paid for any promotional plan."""
        return (
            PaymentTransaction.objects.filter(
                status=PaymentTransaction.TransactionStatus.SUCCESS,
                plan__plan_type=cls.PlanType.PROMOTIONAL,
            )
            .values("company_id")
            .distinct()
            .count()
        )

    @classmethod
    def company_has_promotional_access(cls, company_id):
        """Whether a company has already claimed promotional access historically."""
        return PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS,
            plan__plan_type=cls.PlanType.PROMOTIONAL,
            company_id=company_id,
        ).exists()

    @classmethod
    def get_promotional_remaining_slots(cls):
        """How many promotional slots are still available globally."""
        limit = cls.get_promotional_limit()
        taken = cls.get_promotional_taken_count()
        return max(limit - taken, 0)

    @classmethod
    def can_company_subscribe_promotional(cls, company_id):
        """Check if company can newly claim promotional access under configured cap."""
        if cls.company_has_promotional_access(company_id):
            return True
        return cls.get_promotional_taken_count() < cls.get_promotional_limit()
    
    def get_plan_hierarchy_level(self):
        """Get the hierarchy level of this plan type (lower number = lower tier)"""
        hierarchy = {
            self.PlanType.FREE: 0,
            self.PlanType.BASIC: 1,
            self.PlanType.PROFESSIONAL: 2,
            self.PlanType.ENTERPRISE: 3,
            self.PlanType.PROMOTIONAL: 4,
        }
        return hierarchy.get(self.plan_type, 0)
    
    def get_annual_equivalent_cost(self):
        """
        Calculate the annual equivalent cost of this plan.
        This normalizes prices across different billing intervals.
        Used for display/reporting only — NOT for upgrade/downgrade decisions.
        
        Returns:
            Decimal: The annualized cost (what you'd pay in a year)
        """
        if self.plan_type == self.PlanType.FREE:
            return Decimal('0.00')
        return self.price * Decimal(str(365 / self.get_billing_cycle_days()))
    
    # Billing interval -> number of days in that cycle.
    # Single source of truth: every place that needs a cycle length (next payment
    # date calculations, scheduled downgrades, webhooks) must go through this.
    BILLING_INTERVAL_DAYS = {
        BillingInterval.MONTHLY: 30,
        BillingInterval.SEMI_ANNUAL: 180,
        BillingInterval.ANNUAL: 365,
    }

    FEATURE_NAME_ALIASES = {
        "advanced_employee_profiles": "advanced_profiles",
        "basic_employee_profiles": "basic_profiles",
        "employment_history_tracking": "employment_history_tracking",
        "unlimited_employees": "unlimited_employees",
    }

    @classmethod
    def normalize_feature_name(cls, feature_name):
        """Normalize stored/display feature labels into stable capability keys."""
        if not feature_name:
            return ""

        normalized = re.sub(r"[^a-z0-9]+", "_", str(feature_name).strip().lower()).strip("_")
        return cls.FEATURE_NAME_ALIASES.get(normalized, normalized)
    
    def get_billing_cycle_days(self):
        """Number of days in this plan's billing cycle (defaults to 30 if unknown)."""
        return self.BILLING_INTERVAL_DAYS.get(self.billing_interval, 30)
    
    def compute_next_payment_date(self, from_date=None):
        """
        Compute the next payment date for this plan starting from `from_date`
        (defaults to now). Free plans never have a next payment date.
        """
        if self.plan_type == self.PlanType.FREE:
            return None
        base = from_date or timezone.now()
        return base + timedelta(days=self.get_billing_cycle_days())
    
    class PlanChangeType:
        """Possible outcomes when comparing two plans via `compare_to()`."""
        UPGRADE = "upgrade"
        DOWNGRADE = "downgrade"
        LATERAL = "lateral"
    
    def compare_to(self, other_plan):
        """
        Single source of truth for comparing this plan against another plan.
        Returns one of `PlanChangeType.UPGRADE` / `DOWNGRADE` / `LATERAL`.
        
        Decision rules:
        1. Different plan type -> use tier hierarchy (Free < Basic < Professional < Enterprise)
        2. Same plan type -> use price per invoice:
           - Higher price = bigger upfront commitment = UPGRADE
           - Lower price = smaller commitment = DOWNGRADE
           - Equal price = LATERAL (e.g. billing-interval-only change, no charge)
        
        Examples:
        - Basic Monthly -> Professional Monthly = UPGRADE (different tier)
        - Enterprise Monthly (N50k) -> Enterprise 6-Month (N285k) = UPGRADE (same tier, higher price)
        - Enterprise 6-Month (N285k) -> Enterprise Monthly (N50k) = DOWNGRADE (same tier, lower price)
        """
        if not other_plan:
            return self.PlanChangeType.UPGRADE
        
        self_level = self.get_plan_hierarchy_level()
        other_level = other_plan.get_plan_hierarchy_level()
        
        if self_level != other_level:
            return self.PlanChangeType.UPGRADE if self_level > other_level else self.PlanChangeType.DOWNGRADE
        
        if self.price == other_plan.price:
            return self.PlanChangeType.LATERAL
        return self.PlanChangeType.UPGRADE if self.price > other_plan.price else self.PlanChangeType.DOWNGRADE
    
    def is_higher_tier_than(self, other_plan):
        """Deprecated shim over `compare_to()` — kept for backward compatibility."""
        if not other_plan:
            return True
        return self.compare_to(other_plan) == self.PlanChangeType.UPGRADE
    
    def is_lower_tier_than(self, other_plan):
        """Deprecated shim over `compare_to()` — kept for backward compatibility."""
        if not other_plan:
            return False
        return self.compare_to(other_plan) == self.PlanChangeType.DOWNGRADE
    
    def is_same_tier_as(self, other_plan):
        """Deprecated shim over `compare_to()` — kept for backward compatibility."""
        if not other_plan:
            return False
        return self.compare_to(other_plan) == self.PlanChangeType.LATERAL
    
    def has_feature(self, feature_name):
        """
        Check if this plan includes the given feature.
        Features are stored as a list in the features JSON field.
        
        Args:
            feature_name: The feature to check for (e.g., 'employment_history_tracking')
        
        Returns:
            bool: True if the plan has this feature, False otherwise
        """
        normalized_feature = self.normalize_feature_name(feature_name)
        available_features = {
            self.normalize_feature_name(feature)
            for feature in (self.features or [])
            if feature
        }
        return normalized_feature in available_features
    
    def get_enabled_features(self):
        """
        Return a dictionary mapping feature names to boolean True.
        Useful for API responses that need to show which features are enabled.
        
        Returns:
            dict: e.g., {'employment_history_tracking': True, 'performance_reviews': True}
        """
        if not self.features:
            return {}
        return {
            self.normalize_feature_name(feature): True
            for feature in self.features
            if feature
        }
    
    @classmethod
    def get_upgrade_options(cls, current_plan):
        """Get all plans that are upgrades from the current plan"""
        if not current_plan:
            return cls.objects.filter(is_active=True).exclude(plan_type=cls.PlanType.FREE)
        
        current_level = current_plan.get_plan_hierarchy_level()
        upgrade_plan_types = []
        
        for plan_type, level in [
            (cls.PlanType.FREE, 0),
            (cls.PlanType.BASIC, 1), 
            (cls.PlanType.PROFESSIONAL, 2),
            (cls.PlanType.ENTERPRISE, 3),
            (cls.PlanType.PROMOTIONAL, 4),
        ]:
            if level > current_level:
                upgrade_plan_types.append(plan_type)
        
        return cls.objects.filter(
            is_active=True,
            plan_type__in=upgrade_plan_types
        )
    
    @classmethod
    def get_downgrade_options(cls, current_plan):
        """Get all plans that are downgrades from the current plan"""
        if not current_plan:
            return cls.objects.none()
        
        current_level = current_plan.get_plan_hierarchy_level()
        downgrade_plan_types = []
        
        for plan_type, level in [
            (cls.PlanType.FREE, 0),
            (cls.PlanType.BASIC, 1),
            (cls.PlanType.PROFESSIONAL, 2),
            (cls.PlanType.ENTERPRISE, 3),
            (cls.PlanType.PROMOTIONAL, 4),
        ]:
            if level < current_level:
                downgrade_plan_types.append(plan_type)
        
        return cls.objects.filter(
            is_active=True,
            plan_type__in=downgrade_plan_types
        )


class CompanySubscription(BaseModel):
    """
    Tracks the active subscription for each company.
    Links companies to their current subscription plan.
    """
    
    class SubscriptionStatus(models.TextChoices):
        ACTIVE = "active", _("Active")
        TRIAL = "trial", _("Trial")
        INACTIVE = "inactive", _("Inactive") 
        CANCELLED = "cancelled", _("Cancelled")
        SUSPENDED = "suspended", _("Suspended")
        EXPIRED = "expired", _("Expired")
        PAYMENT_FAILED = "payment_failed", _("Payment Failed")
        ATTENTION = "attention", _("Payment Failed - Attention Required")
    
    # Company relationship
    company = models.OneToOneField(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="subscription"
    )
    
    # Current plan
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_subscriptions"
    )
    
    # Subscription details
    status = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.INACTIVE
    )
    
    # Paystack integration fields
    paystack_subscription_code = models.CharField(
        max_length=CharFieldSizes.MEDIUM, 
        blank=True,
        null=True,
        help_text="Paystack subscription code"
    )
    paystack_customer_code = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        blank=True,
        null=True,
        help_text="Paystack customer code"
    )
    email_token = models.CharField(
        max_length=CharFieldSizes.X_Large,
        blank=True,
        null=True,
        help_text="Paystack email token for subscription management"
    )
    
    # Subscription lifecycle
    start_date = models.DateTimeField(null=True, blank=True)
    end_date = models.DateTimeField(null=True, blank=True)
    next_payment_date = models.DateTimeField(null=True, blank=True)
    next_billing_date = models.DateTimeField(null=True, blank=True)

    # Trial lifecycle
    is_trial = models.BooleanField(default=False)
    is_user_before_trialed = models.BooleanField(default=False, help_text="True if the user has ever received a free trial")
    trial_started_at = models.DateTimeField(null=True, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    trial_charge_retry_count = models.PositiveIntegerField(default=0)
    next_trial_charge_retry_at = models.DateTimeField(null=True, blank=True)

    # Reusable authorization details
    authorization_code = models.CharField(max_length=CharFieldSizes.X_Large, blank=True, null=True)
    authorization_signature = models.CharField(max_length=CharFieldSizes.X_Large, blank=True, null=True)
    payment_brand = models.CharField(max_length=CharFieldSizes.MEDIUM, blank=True, null=True)
    payment_last4 = models.CharField(max_length=CharFieldSizes.EXTRA_SMALL, blank=True, null=True)
    payment_exp_month = models.CharField(max_length=CharFieldSizes.EXTRA_SMALL, blank=True, null=True)
    payment_exp_year = models.CharField(max_length=CharFieldSizes.EXTRA_SMALL, blank=True, null=True)
    last_payment_date = models.DateTimeField(null=True, blank=True)
    
    # Employee usage tracking
    current_employee_count = models.PositiveIntegerField(default=0)
    
    # Pending downgrade tracking
    pending_downgrade_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pending_downgrades",
        help_text="Plan to downgrade to at end of billing period"
    )
    scheduled_downgrade_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Date when pending downgrade should be applied"
    )
    
    # Metadata
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        db_table = "company_subscriptions"
        ordering = ["-created_at"]
    
    def __str__(self):
        return f"{self.company.company_name} - {self.plan} ({self.status})"
    
    def is_active(self):
        """Check if subscription is currently active"""
        return self.status in [self.SubscriptionStatus.ACTIVE, self.SubscriptionStatus.TRIAL]

    def trial_days_remaining(self):
        """Return remaining trial days, if currently in trial."""
        if not self.is_trial or not self.trial_ends_at:
            return None
        delta = self.trial_ends_at - timezone.now()
        return max(delta.days, 0)

    def clear_trial_state(self):
        """Reset all trial-specific fields when subscription exits trial flow."""
        self.is_trial = False
        self.trial_started_at = None
        self.trial_ends_at = None
        self.trial_charge_retry_count = 0
        self.next_trial_charge_retry_at = None
    
    def can_add_employees(self, additional_count=1):
        """Check if company can add more employees based on plan limits"""
        if not self.plan:
            return False
        return (self.current_employee_count + additional_count) <= self.plan.max_employees
    
    def is_over_employee_limit(self):
        """Check if company has exceeded employee limit"""
        if not self.plan:
            return False
        return self.current_employee_count > self.plan.max_employees
    
    def has_access(self, feature_name):
        """
        Check if this company subscription has access to a specific feature.
        This is the main entry point for feature-based access control.
        
        Args:
            feature_name: The feature to check for (e.g., 'employment_history_tracking')
        
        Returns:
            bool: True if the subscription's plan has this feature, False otherwise
        """
        if not self.plan:
            return False
        return self.plan.has_feature(feature_name)
    
    def has_pending_downgrade(self):
        """Check if subscription has a pending downgrade scheduled"""
        return bool(self.pending_downgrade_plan and self.scheduled_downgrade_date)
    
    def schedule_downgrade(self, target_plan, downgrade_date):
        """Schedule a downgrade to be applied at the specified date"""
        self.pending_downgrade_plan = target_plan
        self.scheduled_downgrade_date = downgrade_date
        self.save(update_fields=['pending_downgrade_plan', 'scheduled_downgrade_date'])
    
    def apply_scheduled_downgrade(self):
        """Apply the pending downgrade and clear scheduling fields"""
        if self.has_pending_downgrade():
            old_plan = self.plan
            self.plan = self.pending_downgrade_plan
            self.pending_downgrade_plan = None
            self.scheduled_downgrade_date = None
            self.save(update_fields=['plan', 'pending_downgrade_plan', 'scheduled_downgrade_date'])
            return old_plan
        return None
    
    def cancel_scheduled_downgrade(self):
        """Cancel any pending downgrade"""
        self.pending_downgrade_plan = None
        self.scheduled_downgrade_date = None
        self.save(update_fields=['pending_downgrade_plan', 'scheduled_downgrade_date'])


class PaymentTransaction(BaseModel):
    """
    Log of all payment transactions for subscriptions.
    Tracks both successful and failed payment attempts.
    """
    
    class TransactionStatus(models.TextChoices):
        PENDING = "pending", _("Pending")
        SUCCESS = "success", _("Success")
        FAILED = "failed", _("Failed")
        ABANDONED = "abandoned", _("Abandoned")
        CANCELLED = "cancelled", _("Cancelled")
    
    class TransactionType(models.TextChoices):
        NEW_SUBSCRIPTION = "new_subscription", _("New Subscription")
        TRIAL_AUTH_SETUP = "trial_auth_setup", _("Trial Authorization Setup")
        FIRST_TRIAL_PAYMENT = "first_trial_payment", _("First Trial Payment")
        RENEWAL = "renewal", _("Renewal")
        UPGRADE = "upgrade", _("Upgrade")
        DOWNGRADE = "downgrade", _("Downgrade")
        SCHEDULED_DOWNGRADE = "scheduled_downgrade", _("Scheduled Downgrade")
        PLAN_SWITCH = "plan_switch", _("Plan Switch")
        MANUAL_PAYMENT = "manual_payment", _("Manual Payment")
        FAILED_PAYMENT = "failed_payment", _("Failed Payment")
    
    # Transaction identification
    reference = models.CharField(
        max_length=CharFieldSizes.X_Large,
        unique=True,
        help_text="Unique transaction reference"
    )
    
    # Related entities
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="payment_transactions"
    )
    subscription = models.ForeignKey(
        CompanySubscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_transactions"
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_transactions"
    )
    
    # Transaction details
    amount = models.DecimalField(
        max_digits=DecimalSizes.Price.MAX_DIGITS,
        decimal_places=DecimalSizes.Price.DECIMAL_PLACES,
        help_text="Transaction amount in Naira"
    )
    status = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=TransactionStatus.choices,
        default=TransactionStatus.PENDING
    )
    transaction_type = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=TransactionType.choices,
        default=TransactionType.NEW_SUBSCRIPTION
    )
    
    # Paystack response data
    paystack_response = models.JSONField(
        null=True,
        blank=True,
        help_text="Raw response from Paystack API"
    )
    
    # Additional metadata
    metadata = models.JSONField(default=dict, blank=True)
    
    # Who initiated the transaction
    initiated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="initiated_transactions"
    )
    
    class Meta:
        db_table = "payment_transactions"
        ordering = ["-created_at"]
    
    def __str__(self):
        return f"{self.reference} - {self.company.company_name} - {self.status}"
    
    @property
    def display_amount(self):
        """Format amount for display"""
        return f"₦{self.amount:,.2f}"


class SubscriptionHistory(BaseModel):
    """
    Track subscription changes and upgrades/downgrades for audit purposes.
    """
    
    class ChangeType(models.TextChoices):
        CREATED = "created", _("Created")
        UPGRADED = "upgraded", _("Upgraded")
        DOWNGRADED = "downgraded", _("Downgraded")
        CHANGED = "changed", _("Changed")
        RENEWED = "renewed", _("Renewed")
        CANCELLED = "cancelled", _("Cancelled")
        SUSPENDED = "suspended", _("Suspended")
        REACTIVATED = "reactivated", _("Reactivated")
    
    # Related subscription
    subscription = models.ForeignKey(
        CompanySubscription,
        on_delete=models.CASCADE,
        related_name="history"
    )
    
    # Change details
    change_type = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=ChangeType.choices
    )
    
    # Previous and new plan (for upgrades/downgrades)
    previous_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="previous_plan_history"
    )
    new_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="new_plan_history"
    )
    
    # Change context
    changed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscription_changes"
    )
    reason = models.TextField(blank=True)
    
    # Associated transaction (if any)
    transaction = models.ForeignKey(
        PaymentTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscription_history"
    )
    
    # Additional context
    metadata = models.JSONField(default=dict, blank=True)
    
    class Meta:
        db_table = "subscription_history"
        ordering = ["-created_at"]
    
    def __str__(self):
        return f"{self.subscription.company.company_name} - {self.change_type} - {self.created_at}"