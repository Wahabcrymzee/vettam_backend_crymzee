from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class EmployerActivity(BaseModel):
    class Action(models.TextChoices):
        EMPLOYEE_ADDED = "employee_added", _("Employee Added")
        EMPLOYEE_ONBOARDED = "employee_onboarded", _("Employee Onboarded")
        EMPLOYEE_OFFBOARDED = "employee_offboarded", _("Employee Offboarded")
        REVIEW_CREATED = "review_created", _("Review Created")

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="employer_activities",
    )
    actor = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employer_activities",
    )
    employee = models.ForeignKey(
        "employees.EmployeeProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employer_activities",
    )
    employment_record = models.ForeignKey(
        "employment.EmploymentRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employer_activities",
    )
    review = models.ForeignKey(
        "reviews.PerformanceReview",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employer_activities",
    )
    action = models.CharField(max_length=CharFieldSizes.MEDIUM, choices=Action.choices)
    title = models.CharField(max_length=CharFieldSizes.X_Large)
    description = models.TextField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "employer_activities"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.company} | {self.action} | {self.title}"
