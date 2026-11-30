from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class EmploymentRecord(BaseModel):
    class EmploymentType(models.TextChoices):
        FULL_TIME = "full_time", _("Full Time")
        CONTRACT = "contract", _("Contract")
        PART_TIME = "part_time", _("Part Time")

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        OFFBOARDED = "offboarded", _("Offboarded")
        RESIGNED = "resigned", _("Resigned")
        TERMINATED = "terminated", _("Terminated")
        ACCOUNT_CLOSED = "account_closed", _("Account Closed")

    employee = models.ForeignKey(
        "employees.EmployeeProfile",
        on_delete=models.CASCADE,
        related_name="employment_records",
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="employment_records",
    )
    department = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    designation = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    employment_type = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=EmploymentType.choices,
        default=EmploymentType.FULL_TIME,
    )
    salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    onboarded_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="onboarded_records",
    )
    offboarded_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offboarded_records",
    )
    notes = models.TextField(null=True, blank=True)
    offboard_review = models.TextField(null=True, blank=True)
    review_due_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "employment_records"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee} @ {self.company} | {self.status}"
