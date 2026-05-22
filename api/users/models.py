from django.contrib.auth.models import AbstractUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from api.core.models import (
    BaseModel,
    CharFieldSizes,
    CustomResponse,
    GlobalResponseMessages,
)


class CustomUserManager(BaseUserManager):
    def create_user(self, username, password, **extra_fields):
        if not username:
            raise ValueError("The username field is required")
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, username, password, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self.create_user(username, password, **extra_fields)


class User(AbstractUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "admin", _("Admin")
        EMPLOYEE = "employee", _("Employee")
        EMPLOYER = "employer", _("Employer")

    first_name = None
    last_name = None

    email = models.EmailField()
    phone_number = models.CharField(max_length=CharFieldSizes.SMALL, null=True, blank=True)
    role = models.CharField(max_length=CharFieldSizes.MEDIUM, choices=Role.choices)
    username = models.CharField(max_length=CharFieldSizes.MEDIUM, unique=True)
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    is_notification_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now, null=True)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["email", "role"]
    objects = CustomUserManager()

    class Meta:
        unique_together = [("email", "role")]
        ordering = ["id"]
        db_table = "users"

    @classmethod
    def generate_username(cls, email: str, role: str) -> str:
        return f"{email}_{role}"

    def __str__(self):
        return f"{self.email} | {self.role}"


class ResponseMessage(GlobalResponseMessages):
    user_already_exists = CustomResponse(
        4009, "User already exists!", status.HTTP_409_CONFLICT
    )
    invalid_otp_type = CustomResponse(
        4010, "Invalid otp type!", status.HTTP_400_BAD_REQUEST
    )
    otp_already_used = CustomResponse(
        4011, "OTP is already used!", status.HTTP_401_UNAUTHORIZED
    )
    otp_expired = CustomResponse(4012, "OTP expired!", status.HTTP_401_UNAUTHORIZED)
    wrong_otp_code = CustomResponse(
        4013, "OTP code is not correct!", status.HTTP_401_UNAUTHORIZED
    )
    verification_token_expired = CustomResponse(
        4005, "Token expired!", status.HTTP_401_UNAUTHORIZED
    )
    otp_already_sent = CustomResponse(
        4014, "OTP already sent! Try again after a while", status.HTTP_401_UNAUTHORIZED
    )



