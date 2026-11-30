from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class Dispute(BaseModel):
    class DisputeType(models.TextChoices):
        REVIEW = "review", _("Review")
        WORK_HISTORY = "work_history", _("Work History")

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        INVESTIGATING = "investigating", _("Investigating")
        URGENT = "urgent", _("Urgent")
        RESOLVED = "resolved", _("Resolved")
        REJECTED = "rejected", _("Rejected")
        WITHDRAWN = "withdrawn", _("Withdrawn")

    class Priority(models.TextChoices):
        LOW = "low", _("Low")
        MEDIUM = "medium", _("Medium")
        HIGH = "high", _("High")

    employee = models.ForeignKey(
        "employees.EmployeeProfile",
        on_delete=models.CASCADE,
        related_name="disputes",
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="disputes",
    )
    review = models.ForeignKey(
        "reviews.PerformanceReview",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    employment_record = models.ForeignKey(
        "employment.EmploymentRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    dispute_type = models.CharField(
        max_length=CharFieldSizes.SMALL, choices=DisputeType.choices
    )
    title = models.CharField(max_length=CharFieldSizes.MEDIUM)
    reason = models.TextField()
    status = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Status.choices,
        default=Status.OPEN,
    )
    priority = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_disputes",
    )
    final_decision = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "disputes"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} | {self.status}"


class DisputeMessage(BaseModel):
    class RecipientType(models.TextChoices):
        EMPLOYEE = "employee", _("Employee")
        EMPLOYER = "employer", _("Employer")

    dispute = models.ForeignKey(
        Dispute,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="dispute_messages",
    )
    recipient_type = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=RecipientType.choices,
        default=RecipientType.EMPLOYEE,
    )
    message = models.TextField()
    attachment = models.FileField(
        upload_to="dispute_attachments", null=True, blank=True
    )

    class Meta:
        db_table = "dispute_messages"
        ordering = ["created_at"]

    def __str__(self):
        return f"Message by {self.sender} on dispute #{self.dispute_id}"
