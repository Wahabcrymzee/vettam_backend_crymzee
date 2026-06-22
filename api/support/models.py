from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class SupportTicket(BaseModel):
    class Category(models.TextChoices):
        ACCOUNT_ACCESS = "account_access", _("Account Access")
        PAYMENTS = "payments", _("Payments")
        ONBOARDING = "onboarding", _("Onboarding")
        EMPLOYEE_MANAGEMENT = "employee_management", _("Employee Management")
        REVIEWS_PERFORMANCE = "reviews_performance", _("Reviews & Performance")
        WORK_HISTORY = "work_history", _("Work History")
        DISPUTES = "disputes", _("Disputes")
        NOTIFICATIONS = "notifications", _("Notifications")
        PROFILE_DATA = "profile_data", _("Profile & Data")
        OTHER = "other", _("Other")

    class Priority(models.TextChoices):
        LOW = "low", _("Low")
        MEDIUM = "medium", _("Medium")
        HIGH = "high", _("High")

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        IN_PROGRESS = "in_progress", _("In Progress")
        RESOLVED = "resolved", _("Resolved")
        CLOSED = "closed", _("Closed")

    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="support_tickets",
    )
    subject = models.CharField(max_length=CharFieldSizes.MEDIUM)
    category = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=Category.choices,
    )
    priority = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    description = models.TextField()
    status = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Status.choices,
        default=Status.OPEN,
    )
    assigned_to = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_support_tickets",
    )
    resolved_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_support_tickets",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_tickets"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} | {self.subject} | {self.status}"


class Feedback(BaseModel):
    class Category(models.TextChoices):
        PRODUCT_EXPERIENCE = "product_experience", _("Product Experience")
        BUG_REPORT = "bug_report", _("Bug Report")
        FEATURE_REQUEST = "feature_request", _("Feature Request")
        ONBOARDING_EXPERIENCE = "onboarding_experience", _("Onboarding Experience")
        REVIEWS_EXPERIENCE = "reviews_experience", _("Reviews Experience")
        DASHBOARD_UI = "dashboard_ui", _("Dashboard & UI")
        NOTIFICATIONS = "notifications", _("Notifications")
        OTHER = "other", _("Other")

    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="feedbacks",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    category = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=Category.choices,
    )
    feedback = models.TextField()

    class Meta:
        db_table = "feedbacks"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} | {self.rating}/5 | {self.category}"


class TicketRemark(BaseModel):
    """Remarks/notes added by admins when closing or updating support tickets"""
    ticket = models.ForeignKey(
        SupportTicket,
        on_delete=models.CASCADE,
        related_name="remarks",
    )
    admin = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ticket_remarks",
    )
    remark = models.TextField()

    class Meta:
        db_table = "support_ticket_remarks"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.ticket.id} | {self.admin} | {self.created_at}"
