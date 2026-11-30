from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class EmployeeProfile(BaseModel):
    class Gender(models.TextChoices):
        MALE = "male", _("Male")
        FEMALE = "female", _("Female")
        OTHER = "other", _("Other")

    user = models.OneToOneField(
        "users.User",
        on_delete=models.CASCADE,
        related_name="employee_profile",
    )
    first_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    last_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    profile_picture = models.ImageField(
        upload_to="employee_pictures", null=True, blank=True
    )
    nin_number = models.CharField(max_length=CharFieldSizes.SMALL, unique=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Gender.choices,
        null=True,
        blank=True,
    )
    designation = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    industry = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    address = models.CharField(max_length=CharFieldSizes.X_Large, null=True, blank=True)
    city = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    state = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    country = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)

    class Meta:
        db_table = "employee_profiles"
        ordering = ["id"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} | {self.nin_number}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def is_deleted(self):
        """True when the employee closed their account (soft delete)."""
        return self.user.is_deleted


class EmployeeBankDetail(BaseModel):
    class AccountType(models.TextChoices):
        SAVINGS = "savings", _("Savings")
        DOMICILIARY = "domiciliary", _("Domiciliary")
        CURRENT = "current", _("Current")

    employee = models.OneToOneField(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="bank_detail",
    )
    bank_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    account_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    account_number = models.CharField(max_length=CharFieldSizes.SMALL)
    account_type = models.CharField(
        max_length=CharFieldSizes.SMALL, choices=AccountType.choices
    )

    class Meta:
        db_table = "employee_bank_details"
        ordering = ["id"]

    def __str__(self):
        return f"{self.employee} | {self.bank_name}"


class EmployeeAccountEvent(BaseModel):
    """Append-only audit trail of an employee account's delete / rejoin lifecycle."""

    class Event(models.TextChoices):
        DELETED = "deleted", _("Account Deleted")
        REJOIN_REQUESTED = "rejoin_requested", _("Rejoin Requested")
        REJOIN_APPROVED = "rejoin_approved", _("Rejoin Approved")
        REJOIN_REJECTED = "rejoin_rejected", _("Rejoin Rejected")
        REJOIN_EXPIRED = "rejoin_expired", _("Rejoin Request Expired")

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.PROTECT,
        related_name="account_events",
    )
    event = models.CharField(max_length=CharFieldSizes.SMALL, choices=Event.choices)
    actor = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_account_events",
    )
    reason = models.TextField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "employee_account_events"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.employee} | {self.event}"


class EmployeeRejoinRequest(BaseModel):
    """
    A request from a person registering with the NIN of a closed (soft-deleted)
    employee account. An admin reviews it; on approval the original account is
    restored using the details submitted here.
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        EXPIRED = "expired", _("Expired")

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.PROTECT,
        related_name="rejoin_requests",
    )
    status = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    # Details submitted through the registration form (all applied on approval).
    email = models.EmailField()
    phone_number = models.CharField(max_length=CharFieldSizes.SMALL)
    first_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    last_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    date_of_birth = models.DateField(null=True, blank=True)
    designation = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    industry = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    profile_picture = models.ImageField(upload_to="rejoin_pictures", null=True, blank=True)
    # Hashed with make_password(); wiped as soon as the request is decided.
    password_hash = models.CharField(max_length=CharFieldSizes.X_Large, blank=True, default="")

    reviewed_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_rejoin_requests",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(null=True, blank=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "employee_rejoin_requests"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee"],
                condition=Q(status="pending"),
                name="one_pending_rejoin_per_employee",
            ),
        ]

    def __str__(self):
        return f"Rejoin #{self.pk} | {self.employee} | {self.status}"
