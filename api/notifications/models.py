from django.db import models
from django.conf import settings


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
        
        # Employee notifications
        EMPLOYEE_ADDED = "employee_added", "Employee Added"
        EMPLOYEE_REMOVED = "employee_removed", "Employee Removed"
        EMPLOYEE_HISTORY_UPDATED = "employee_history_updated", "Employee History Updated"
        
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
    )
    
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


