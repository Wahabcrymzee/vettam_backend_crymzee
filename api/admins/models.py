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
                "rejoin_requests.view", "rejoin_requests.manage",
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
                "rejoin_requests.view", "rejoin_requests.manage",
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


class AdminActivityLog(BaseModel):
    class Action(models.TextChoices):
        # Disputes
        DISPUTE_UPDATED = "dispute_updated", _("Dispute Updated")
        DISPUTE_RESOLVED = "dispute_resolved", _("Dispute Resolved")
        DISPUTE_MARKED_URGENT = "dispute_marked_urgent", _("Dispute Marked Urgent")
        DISPUTE_MESSAGE_SENT = "dispute_message_sent", _("Dispute Message Sent")
        # Companies
        COMPANY_UPDATED = "company_updated", _("Company Updated")
        COMPANY_ACTIVATED = "company_activated", _("Company Activated")
        COMPANY_DEACTIVATED = "company_deactivated", _("Company Deactivated")
        COMPANY_DELETED = "company_deleted", _("Company Deleted")
        # Employees
        EMPLOYEE_UPDATED = "employee_updated", _("Employee Updated")
        EMPLOYEE_ACTIVATED = "employee_activated", _("Employee Activated")
        EMPLOYEE_DEACTIVATED = "employee_deactivated", _("Employee Deactivated")
        # Staff / Invitations
        STAFF_INVITED = "staff_invited", _("Staff Invited")
        STAFF_DEACTIVATED = "staff_deactivated", _("Staff Deactivated")
        STAFF_REACTIVATED = "staff_reactivated", _("Staff Reactivated")
        INVITATION_CANCELLED = "invitation_cancelled", _("Invitation Cancelled")
        # Support Tickets
        TICKET_UPDATED = "ticket_updated", _("Ticket Updated")
        TICKET_RESOLVED = "ticket_resolved", _("Ticket Resolved")
        # Employee account lifecycle
        REJOIN_APPROVED = "rejoin_approved", _("Rejoin Request Approved")
        REJOIN_REJECTED = "rejoin_rejected", _("Rejoin Request Rejected")

    admin = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="activity_logs",
    )
    action = models.CharField(
        max_length=CharFieldSizes.MEDIUM,
        choices=Action.choices,
    )
    description = models.TextField()
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "admin_activity_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.admin} | {self.action} | {self.created_at}"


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