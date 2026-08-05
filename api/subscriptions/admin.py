"""
Django admin configuration for subscription management.
Provides comprehensive admin interface for managing plans, subscriptions, and transactions.
"""

from django.contrib import admin
from django.db.models import Count, Sum
from django.utils.html import format_html
from django.utils import timezone
from django.urls import reverse
from django.utils.safestring import mark_safe

from api.subscriptions.models import (
    SubscriptionPlan,
    CompanySubscription,
    PaymentTransaction,
    SubscriptionHistory
)


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    """
    Admin interface for subscription plans.
    Allows super admin to manage plan details and pricing.
    """
    list_display = [
        'name', 'plan_type', 'paystack_plan_code', 'billing_interval', 'display_price',
        'max_employees', 'subscriber_count', 'is_active', 'created_at'
    ]
    list_filter = ['plan_type', 'billing_interval', 'is_active', 'created_at']
    search_fields = ['name', 'description', 'paystack_plan_code']
    ordering = ['plan_type', 'billing_interval']
    readonly_fields = ['created_at', 'updated_at', 'subscriber_count', 'total_revenue']
    
    fieldsets = (
        ('Plan Information', {
            'fields': ('name', 'plan_type', 'billing_interval', 'description')
        }),
        ('Plan Configuration', {
            'fields': ('features', 'max_employees', 'price', 'is_active')
        }),
        ('Paystack Integration', {
            'fields': ('paystack_plan_code',),
            'description': 'Paystack plan code from your Paystack dashboard'
        }),
        ('Statistics', {
            'fields': ('subscriber_count', 'total_revenue'),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    def subscriber_count(self, obj):
        """Count active subscribers for this plan"""
        count = obj.company_subscriptions.filter(
            status=CompanySubscription.SubscriptionStatus.ACTIVE
        ).count()
        return count
    subscriber_count.short_description = 'Active Subscribers'
    
    def total_revenue(self, obj):
        """Calculate total revenue from this plan"""
        revenue = obj.payment_transactions.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS
        ).aggregate(total=Sum('amount'))['total'] or 0
        return f"₦{revenue:,.2f}"
    total_revenue.short_description = 'Total Revenue'
    
    def get_queryset(self, request):
        """Optimize queryset with related data"""
        queryset = super().get_queryset(request)
        return queryset.prefetch_related('company_subscriptions', 'payment_transactions')


@admin.register(CompanySubscription)
class CompanySubscriptionAdmin(admin.ModelAdmin):
    """
    Admin interface for company subscriptions.
    """
    actions = ['expire_trial_now']
    list_display = [
        'company_link', 'plan_link', 'status_badge', 'employee_usage', 'is_trial',
        'trial_ends_at', 'start_date', 'next_payment_date', 'created_at'
    ]
    list_filter = [
        'status', 'plan__plan_type', 'plan__billing_interval',
        'start_date', 'created_at'
    ]
    search_fields = ['company__name', 'plan__name', 'paystack_customer_code']
    ordering = ['-created_at']
    readonly_fields = [
        'created_at', 'updated_at', 'employee_usage_details',
        'subscription_health', 'payment_history_link'
    ]
    
    fieldsets = (
        ('Subscription Details', {
            'fields': ('company', 'plan', 'status')
        }),
        ('Trial Lifecycle', {
            'fields': ('is_trial', 'trial_started_at', 'trial_ends_at', 'trial_charge_retry_count', 'next_trial_charge_retry_at')
        }),
        ('Subscription Timeline', {
            'fields': ('start_date', 'end_date', 'next_payment_date', 'next_billing_date')
        }),
        ('Employee Management', {
            'fields': ('current_employee_count', 'employee_usage_details')
        }),
        ('Paystack Integration', {
            'fields': (
                'paystack_subscription_code', 'paystack_customer_code', 'email_token'
            ),
            'classes': ('collapse',)
        }),
        ('Health & Analytics', {
            'fields': ('subscription_health', 'payment_history_link'),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('metadata', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    def company_link(self, obj):
        """Create clickable link to company"""
        if obj.company:
            url = reverse('admin:companies_company_change', args=[obj.company.id])
            return format_html('<a href="{}">{}</a>', url, obj.company.company_name)
        return '-'
    company_link.short_description = 'Company'
    
    def plan_link(self, obj):
        """Create clickable link to plan"""
        if obj.plan:
            url = reverse('admin:subscriptions_subscriptionplan_change', args=[obj.plan.id])
            return format_html('<a href="{}">{}</a>', url, obj.plan.name)
        return '-'
    plan_link.short_description = 'Plan'
    
    def status_badge(self, obj):
        """Display status with color coding"""
        colors = {
            'active': 'green',
            'inactive': 'gray',
            'cancelled': 'red',
            'suspended': 'orange',
            'expired': 'red',
            'attention': 'orange'
        }
        color = colors.get(obj.status, 'gray')
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'
    
    def employee_usage(self, obj):
        """Show employee usage as progress bar"""
        if not obj.plan:
            return '-'

        max_employees = obj.plan.max_employees
        if max_employees <= 0:
            return format_html('{}/{} <span style="color: gray;">(0%)</span>', obj.current_employee_count, max_employees)

        percentage = (obj.current_employee_count / max_employees) * 100
        color = 'green' if percentage <= 80 else 'orange' if percentage <= 100 else 'red'
        percentage_str = f"{percentage:.1f}"

        return format_html(
            '{}/{} <span style="color: {};">({}%)</span>',
            obj.current_employee_count, max_employees, color, percentage_str
        )
    employee_usage.short_description = 'Employee Usage'

    def employee_usage_details(self, obj):
        """Detailed employee usage information"""
        if not obj.plan:
            return 'No plan assigned'

        max_employees = obj.plan.max_employees
        if max_employees <= 0:
            usage_info = f"""
            Current Employees: {obj.current_employee_count}
            Maximum Allowed: {max_employees}
            Remaining Slots: 0
            Usage Percentage: 0.0%
            Over Limit: No
            """
            return mark_safe(usage_info.replace('\n', '<br>'))

        usage_info = f"""
        Current Employees: {obj.current_employee_count}
        Maximum Allowed: {max_employees}
        Remaining Slots: {max_employees - obj.current_employee_count}
        Usage Percentage: {(obj.current_employee_count / max_employees) * 100:.1f}%
        Over Limit: {'Yes' if obj.is_over_employee_limit() else 'No'}
        """
        return mark_safe(usage_info.replace('\n', '<br>'))
    employee_usage_details.short_description = 'Employee Usage Details'
    
    def subscription_health(self, obj):
        """Display subscription health indicators"""
        health_indicators = []
        
        # Check if subscription is active
        if obj.is_active():
            health_indicators.append('✅ Active')
        else:
            health_indicators.append('❌ Inactive')
        
        # Check employee limit
        if obj.plan and not obj.is_over_employee_limit():
            health_indicators.append('✅ Within Employee Limit')
        elif obj.plan:
            health_indicators.append('⚠️ Over Employee Limit')
        
        # Check next payment date
        if obj.next_payment_date and obj.next_payment_date > timezone.now():
            health_indicators.append('✅ Payment Up to Date')
        else:
            health_indicators.append('⚠️ Payment Due')
        
        return mark_safe('<br>'.join(health_indicators))
    subscription_health.short_description = 'Health Check'
    
    def payment_history_link(self, obj):
        """Link to payment history"""
        url = reverse('admin:subscriptions_paymenttransaction_changelist')
        return format_html(
            '<a href="{}?subscription__id={}">View Payment History</a>',
            url, obj.id
        )
    payment_history_link.short_description = 'Payment History'
    
    def get_queryset(self, request):
        """Optimize queryset"""
        queryset = super().get_queryset(request)
        return queryset.select_related('company', 'plan')

    def get_readonly_fields(self, request, obj=None):
        """Keep trial lifecycle fields editable on the admin change form."""
        readonly_fields = list(super().get_readonly_fields(request, obj))
        editable_trial_fields = {
            'is_trial',
            'trial_started_at',
            'trial_ends_at',
            'trial_charge_retry_count',
            'next_trial_charge_retry_at',
        }
        return [field for field in readonly_fields if field not in editable_trial_fields]

    def expire_trial_now(self, request, queryset):
        """Set selected trial subscriptions to expire immediately for testing."""
        updated = 0
        for subscription in queryset:
            if not subscription.is_trial:
                continue
            subscription.trial_ends_at = timezone.now()
            subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
            subscription.save(update_fields=['trial_ends_at', 'status', 'updated_at'])
            updated += 1

        self.message_user(request, f"Set {updated} trial subscriptions to expire now.")
    expire_trial_now.short_description = 'Expire selected trials now'


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    """
    Admin interface for payment transactions.
    """
    list_display = [
        'reference', 'company_link', 'plan_link', 'display_amount',
        'status_badge', 'transaction_type', 'created_at'
    ]
    list_filter = [
        'status', 'transaction_type', 'plan__plan_type',
        'created_at', 'updated_at'
    ]
    search_fields = [
        'reference', 'company__name', 'plan__name',
        'initiated_by__first_name', 'initiated_by__last_name'
    ]
    ordering = ['-created_at']
    readonly_fields = [
        'reference', 'created_at', 'updated_at', 'paystack_response_formatted'
    ]
    
    fieldsets = (
        ('Transaction Details', {
            'fields': ('reference', 'company', 'subscription', 'plan')
        }),
        ('Amount & Status', {
            'fields': ('amount', 'status', 'transaction_type')
        }),
        ('User Information', {
            'fields': ('initiated_by',)
        }),
        ('Paystack Response', {
            'fields': ('paystack_response_formatted',),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('metadata', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    def company_link(self, obj):
        """Create clickable link to company"""
        if obj.company:
            url = reverse('admin:companies_company_change', args=[obj.company.id])
            return format_html('<a href="{}">{}</a>', url, obj.company.company_name)
        return '-'
    company_link.short_description = 'Company'
    
    def plan_link(self, obj):
        """Create clickable link to plan"""
        if obj.plan:
            url = reverse('admin:subscriptions_subscriptionplan_change', args=[obj.plan.id])
            return format_html('<a href="{}">{}</a>', url, obj.plan.name)
        return '-'
    plan_link.short_description = 'Plan'
    
    def status_badge(self, obj):
        """Display status with color coding"""
        colors = {
            'pending': 'orange',
            'success': 'green',
            'failed': 'red',
            'abandoned': 'gray',
            'cancelled': 'red'
        }
        color = colors.get(obj.status, 'gray')
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'
    
    def paystack_response_formatted(self, obj):
        """Format Paystack response for better readability"""
        if not obj.paystack_response:
            return 'No response data'
        
        import json
        try:
            formatted = json.dumps(obj.paystack_response, indent=2)
            return format_html('<pre>{}</pre>', formatted)
        except Exception:
            return str(obj.paystack_response)
    paystack_response_formatted.short_description = 'Paystack Response'
    
    def get_queryset(self, request):
        """Optimize queryset"""
        queryset = super().get_queryset(request)
        return queryset.select_related('company', 'plan', 'initiated_by')


@admin.register(SubscriptionHistory)
class SubscriptionHistoryAdmin(admin.ModelAdmin):
    """
    Admin interface for subscription history.
    """
    list_display = [
        'subscription_link', 'change_type_badge', 'previous_plan_name',
        'new_plan_name', 'changed_by_name', 'created_at'
    ]
    list_filter = ['change_type', 'created_at']
    search_fields = [
        'subscription__company__name', 'previous_plan__name',
        'new_plan__name', 'reason'
    ]
    ordering = ['-created_at']
    readonly_fields = ['created_at']
    
    fieldsets = (
        ('Change Details', {
            'fields': ('subscription', 'change_type', 'reason')
        }),
        ('Plan Changes', {
            'fields': ('previous_plan', 'new_plan')
        }),
        ('Context', {
            'fields': ('changed_by', 'transaction')
        }),
        ('Metadata', {
            'fields': ('metadata', 'created_at'),
            'classes': ('collapse',)
        })
    )
    
    def subscription_link(self, obj):
        """Create clickable link to subscription"""
        url = reverse('admin:subscriptions_companysubscription_change', 
                     args=[obj.subscription.id])
        return format_html(
            '<a href="{}">{}</a>', 
            url, obj.subscription.company.company_name
        )
    subscription_link.short_description = 'Subscription'
    
    def change_type_badge(self, obj):
        """Display change type with color coding"""
        colors = {
            'created': 'green',
            'upgraded': 'blue',
            'downgraded': 'orange',
            'renewed': 'green',
            'cancelled': 'red',
            'suspended': 'orange',
            'reactivated': 'green'
        }
        color = colors.get(obj.change_type, 'gray')
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color, obj.get_change_type_display()
        )
    change_type_badge.short_description = 'Change Type'
    
    def previous_plan_name(self, obj):
        """Get previous plan name"""
        return obj.previous_plan.name if obj.previous_plan else '-'
    previous_plan_name.short_description = 'Previous Plan'
    
    def new_plan_name(self, obj):
        """Get new plan name"""
        return obj.new_plan.name if obj.new_plan else '-'
    new_plan_name.short_description = 'New Plan'
    
    def changed_by_name(self, obj):
        """Get name of user who made the change"""
        if obj.changed_by:
            return f"{obj.changed_by.first_name} {obj.changed_by.last_name}".strip()
        return 'System'
    changed_by_name.short_description = 'Changed By'
    
    def get_queryset(self, request):
        """Optimize queryset"""
        queryset = super().get_queryset(request)
        return queryset.select_related(
            'subscription__company', 'previous_plan', 'new_plan', 'changed_by'
        )


# Admin dashboard customization
admin.site.site_header = "VettamHR Subscription Management"
admin.site.site_title = "VettamHR Admin"
admin.site.index_title = "Subscription Management Dashboard"