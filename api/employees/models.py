from django.db import models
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
