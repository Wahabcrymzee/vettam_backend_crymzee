import uuid
from datetime import timedelta

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class AdminProfile(BaseModel):
    class AdminRole(models.TextChoices):
        SUPER_ADMIN = "super_admin", _("Super Admin")
        ADMIN = "admin", _("Admin")
        DISPUTE_MANAGER = "dispute_manager", _("Dispute Manager")

    user = models.OneToOneField(
        "users.User",
        on_delete=models.CASCADE,
        related_name="admin_profile",
    )
    admin_role = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=AdminRole.choices,
    )
    first_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    last_name = models.CharField(max_length=CharFieldSizes.MEDIUM)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_admin_profiles",
    )
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "admin_profiles"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} | {self.get_admin_role_display()}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def can_invite_role(self, target_role):
        """Check if this admin can invite the target role"""
        if self.admin_role == self.AdminRole.SUPER_ADMIN:
            return True  # Super Admin can invite anyone
        elif self.admin_role == self.AdminRole.ADMIN:
            return target_role in [self.AdminRole.ADMIN, self.AdminRole.DISPUTE_MANAGER]
        else:
            return False  # Dispute Manager can't invite anyone

    def get_permissions(self):
        """Return list of permissions for this admin role"""
        base_permissions = ["dashboard.view"]
        
        if self.admin_role == self.AdminRole.SUPER_ADMIN:
            return [
                "dashboard.view", "dashboard.action",
                "analytics.view", 
                "companies.view", "companies.edit",
                "staff.view", "staff.edit", "staff.reveal_nin",
                "disputes.view", "disputes.edit", "disputes.resolve",
                "invitations.create_all", "invitations.manage",
                "activity_logs.view",
                "subscriptions.view", "subscriptions.manage",
                "chat.access",
            ]
        elif self.admin_role == self.AdminRole.ADMIN:
            return [
                "dashboard.view", "dashboard.limited_action",
                "analytics.view",
                "companies.view", "companies.edit",
                "staff.view",
                "disputes.view", "disputes.edit", "disputes.resolve",
                "invitations.create_limited",
                "chat.access",
            ]
        else:  # DISPUTE_MANAGER
            return [
                "dashboard.view",
                "companies.view",
                "staff.view",
                "disputes.view", "disputes.edit", "disputes.resolve",
                "chat.access",
            ]


class AdminInvitation(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        ACCEPTED = "accepted", _("Accepted")
        EXPIRED = "expired", _("Expired")
        CANCELLED = "cancelled", _("Cancelled")

    email = models.EmailField()
    admin_role = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=AdminProfile.AdminRole.choices,
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True)
    invited_by = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="sent_admin_invitations",
    )
    invited_admin_name = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        help_text="Full name for the invited admin"
    )
    status = models.CharField(
        max_length=CharFieldSizes.SMALL,
        choices=Status.choices,
        default=Status.PENDING,
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_admin_invitation",
    )

    class Meta:
        db_table = "admin_invitations"
        ordering = ["-created_at"]
        unique_together = [("email", "status")]  # One pending invitation per email

    def __str__(self):
        return f"{self.email} | {self.get_admin_role_display()} | {self.status}"

    def save(self, *args, **kwargs):
        if not self.expires_at:
            # Set expiration to 7 days from now
            self.expires_at = timezone.now() + timedelta(days=7)
        super().save(*args, **kwargs)

    def is_expired(self):
        return timezone.now() > self.expires_at

    def is_valid(self):
        return (
            self.status == self.Status.PENDING and 
            not self.is_expired()
        )