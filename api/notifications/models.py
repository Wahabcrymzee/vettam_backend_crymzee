from django.db import models
from django.conf import settings
from django.db.models import Count


class Notification(models.Model):
    """
    Comprehensive notification system for employers and admins.
    Supports various notification types: disputes, reviews, subscriptions, etc.
    """
    
    class NotificationType(models.TextChoices):
        # Dispute notifications
        DISPUTE_RAISED = "dispute_raised", "Dispute Raised"
        DISPUTE_RESPONDED = "dispute_responded", "Dispute Response"
        DISPUTE_RESOLVED = "dispute_resolved", "Dispute Resolved"
        
        # Performance review notifications
        REVIEW_DUE = "review_due", "Performance Review Due"
        REVIEW_PENDING = "review_pending", "Performance Review Pending"
        REVIEW_COMPLETED = "review_completed", "Performance Review Completed"
        REVIEW_OVERDUE = "review_overdue", "Performance Review Overdue"
        
        # Subscription notifications
        SUBSCRIPTION_EXPIRING = "subscription_expiring", "Subscription Expiring Soon"
        SUBSCRIPTION_EXPIRED = "subscription_expired", "Subscription Expired"
        SUBSCRIPTION_UPGRADED = "subscription_upgraded", "Subscription Upgraded"
        SUBSCRIPTION_DOWNGRADED = "subscription_downgraded", "Subscription Downgraded"
        SUBSCRIPTION_CANCELLED = "subscription_cancelled", "Subscription Cancelled"
        TRIAL_STARTED = "trial_started", "Trial Started"
        TRIAL_ENDING = "trial_ending", "Trial Ending Soon"
        TRIAL_EXPIRED = "trial_expired", "Trial Expired"
        TRIAL_PAYMENT_SUCCESS = "trial_payment_success", "Trial Payment Successful"
        TRIAL_PAYMENT_FAILED = "trial_payment_failed", "Trial Payment Failed"
        
        # Employee notifications
        EMPLOYEE_ADDED = "employee_added", "Employee Added"
        EMPLOYEE_REMOVED = "employee_removed", "Employee Removed"
        EMPLOYEE_HISTORY_UPDATED = "employee_history_updated", "Employee History Updated"
        EMPLOYEE_ACCOUNT_CLOSED = "employee_account_closed", "Employee Account Closed"

        # Account lifecycle (admin)
        REJOIN_REQUESTED = "rejoin_requested", "Rejoin Request Submitted"
        
        # Admin actions
        ADMIN_ACTION = "admin_action", "Admin Action"
        SYSTEM = "system", "System Notification"

    DISPUTE_STAT_TYPES = (
        NotificationType.DISPUTE_RAISED,
        NotificationType.DISPUTE_RESPONDED,
        NotificationType.DISPUTE_RESOLVED,
    )
    REVIEW_DUE_STAT_TYPES = (
        NotificationType.REVIEW_DUE,
        NotificationType.REVIEW_PENDING,
    )
    REVIEW_OVERDUE_STAT_TYPES = (NotificationType.REVIEW_OVERDUE,)
    REVIEW_COMPLETED_STAT_TYPES = (NotificationType.REVIEW_COMPLETED,)
    SUBSCRIPTION_WARNING_STAT_TYPES = (
        NotificationType.SUBSCRIPTION_EXPIRING,
        NotificationType.SUBSCRIPTION_EXPIRED,
        NotificationType.SUBSCRIPTION_UPGRADED,
        NotificationType.SUBSCRIPTION_DOWNGRADED,
        NotificationType.SUBSCRIPTION_CANCELLED,
        NotificationType.TRIAL_STARTED,
        NotificationType.TRIAL_ENDING,
        NotificationType.TRIAL_EXPIRED,
        NotificationType.TRIAL_PAYMENT_SUCCESS,
        NotificationType.TRIAL_PAYMENT_FAILED,
    )
    EMPLOYEE_STAT_TYPES = (
        NotificationType.EMPLOYEE_ADDED,
        NotificationType.EMPLOYEE_REMOVED,
        NotificationType.EMPLOYEE_HISTORY_UPDATED,
        NotificationType.EMPLOYEE_ACCOUNT_CLOSED,
    )
    ADMIN_STAT_TYPES = (
        NotificationType.ADMIN_ACTION,
        NotificationType.SYSTEM,
        NotificationType.REJOIN_REQUESTED,
    )
    STAT_CATEGORIES = (
        ("disputes", DISPUTE_STAT_TYPES),
        ("reviews_due", REVIEW_DUE_STAT_TYPES),
        ("reviews_overdue", REVIEW_OVERDUE_STAT_TYPES),
        ("completed", REVIEW_COMPLETED_STAT_TYPES),
        ("subscription_warnings", SUBSCRIPTION_WARNING_STAT_TYPES),
        ("employees", EMPLOYEE_STAT_TYPES),
        ("admin", ADMIN_STAT_TYPES),
    )

    @classmethod
    def build_category_breakdown(cls, type_counts, stat_types):
        """Return per-type counts followed by a collective total for a category."""
        breakdown = {stat_type: type_counts.get(stat_type, 0) for stat_type in stat_types}
        breakdown["total"] = sum(breakdown.values())
        return breakdown

    @classmethod
    def build_user_stats(cls, queryset, *, support_ticket_count):
        type_counts = {
            row["notification_type"]: row["count"]
            for row in queryset.values("notification_type").annotate(count=Count("id"))
        }

        stats_data = {
            "total": sum(type_counts.values()),
            "unread_count": queryset.filter(is_read=False).count(),
            "priority_notifications": queryset.filter(is_priority=True).count(),
            "support_tickets": support_ticket_count,
        }

        for category_name, stat_types in cls.STAT_CATEGORIES:
            stats_data[category_name] = cls.build_category_breakdown(type_counts, stat_types)

        return stats_data
    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    
    # Notification content
    title = models.CharField(max_length=255)
    body = models.TextField()
    notification_type = models.CharField(
        max_length=50,
        choices=NotificationType.choices,
        default=NotificationType.SYSTEM
    )
    
    # Status tracking
    is_read = models.BooleanField(default=False)
    
    # Reference data
    data = models.JSONField(blank=True, null=True, default=dict)
    ref_id = models.IntegerField(null=True, blank=True)
    
    # Priority and timestamps
    is_priority = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Notification"
        verbose_name_plural = "Notifications"
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['user', 'is_read']),
            models.Index(fields=['user', 'notification_type']),
        ]

    def __str__(self):
        return f"{self.title} - {self.user.email}"
    
    def mark_as_read(self):
        """Mark notification as read"""
        self.is_read = True
        self.save(update_fields=['is_read'])
    
    def mark_as_unread(self):
        """Mark notification as unread"""
        self.is_read = False
        self.save(update_fields=['is_read'])


