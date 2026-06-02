from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class Company(BaseModel):
    owner_user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="companies",
    )
    company_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    registration_number = models.CharField(max_length=CharFieldSizes.MEDIUM, unique=True)
    business_email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=CharFieldSizes.SMALL, null=True, blank=True)
    address = models.CharField(max_length=CharFieldSizes.X_Large, null=True, blank=True)
    city = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    state = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    country = models.CharField(max_length=CharFieldSizes.MEDIUM, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "companies"
        ordering = ["id"]

    def __str__(self):
        return self.company_name


class CompanyBankDetail(BaseModel):
    class AccountType(models.TextChoices):
        SAVINGS = "savings", _("Savings")
        DOMICILIARY = "domiciliary", _("Domiciliary")
        CURRENT = "current", _("Current")

    company = models.OneToOneField(
        Company,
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
        db_table = "company_bank_details"
        ordering = ["id"]

    def __str__(self):
        return f"{self.company} | {self.bank_name}"


class CompanyMember(BaseModel):
    class MemberRole(models.TextChoices):
        OWNER = "owner", _("Owner")
        HR = "hr", _("HR")
        MANAGER = "manager", _("Manager")

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="members",
    )
    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )
    role = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=MemberRole.choices,
        default=MemberRole.OWNER,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "company_members"
        ordering = ["id"]
        unique_together = [("company", "user")]

    def __str__(self):
        return f"{self.user} | {self.company} | {self.role}"
