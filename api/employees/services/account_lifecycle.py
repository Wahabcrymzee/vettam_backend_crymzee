"""
Employee account lifecycle: self-service deletion (soft delete) and rejoining.

Single source of truth for:
- closing an employee account and applying the data-retention rules
  (docs/EMPLOYEE_DELETION_REJOIN_PLAN.md §2)
- blocking a closed account's NIN from being added / onboarded by employers
- rejoin requests (submit / approve / reject / expire)

Views and serializers must go through these functions instead of re-implementing
any of the rules, so there is one code path to reason about and test.
"""
import logging
import uuid
from datetime import timedelta

from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from api.disputes.models import Dispute
from api.employees.models import (
    EmployeeAccountEvent,
    EmployeeBankDetail,
    EmployeeProfile,
    EmployeeRejoinRequest,
)
from api.employees.services import emails
from api.employment.models import EmploymentRecord
from api.jwtauth.models import OTP
from api.notifications.models import Notification

logger = logging.getLogger(__name__)

User = get_user_model()

OPEN_DISPUTE_STATUSES = (
    Dispute.Status.OPEN,
    Dispute.Status.INVESTIGATING,
    Dispute.Status.URGENT,
)

CLOSED_ACCOUNT_NIN_MESSAGE = (
    "This NIN belongs to a closed VettamHR account. The employee must rejoin through "
    "the VettamHR app before they can be added."
)

RETENTION_SUMMARY = {
    "kept": [
        "Name, NIN, date of birth, email and phone number (visible to VettamHR administrators only)",
        "Employment history, performance reviews and review comments",
        "Disputes, dispute messages, chat messages and support tickets",
    ],
    "removed": [
        "Password and all active sessions",
        "Bank details",
        "Profile picture",
        "Gender, designation, industry and address",
        "Your notifications and registered devices",
    ],
}


class AccountLifecycleError(APIException):
    """
    Business-rule violation in the account lifecycle.

    Rendered by the project's exception handler as
    {"key": "validations", "messages": {<field>: [<message>], "code": <code>, ...extra}}.
    """

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code, message, *, field="non_field", http_status=400, extra=None):
        self.code = code
        self.message = message
        self.status_code = http_status
        detail = {field: [message], "code": code}
        detail.update(extra or {})
        super().__init__(detail=detail, code=code)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def normalize_nin(value):
    return str(value or "").strip()


def mask_email(email):
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def _fmt_date(value):
    return value.strftime("%B %d, %Y") if value else ""


def _cooldown_days():
    return int(getattr(settings, "REJOIN_REJECTION_COOLDOWN_DAYS", 7))


def _expiry_days():
    return int(getattr(settings, "REJOIN_REQUEST_EXPIRY_DAYS", 30))


def get_closed_profile_by_nin(nin):
    """Return the soft-deleted EmployeeProfile with this NIN, if any."""
    return (
        EmployeeProfile.objects.select_related("user")
        .filter(nin_number=normalize_nin(nin), user__account_status=User.AccountStatus.DELETED)
        .first()
    )


def ensure_nin_not_closed(nin, *, field="nin_number"):
    """Employers / admins may not add, look up or onboard a closed account's NIN."""
    if get_closed_profile_by_nin(nin):
        raise AccountLifecycleError(
            "nin_belongs_to_closed_account",
            CLOSED_ACCOUNT_NIN_MESSAGE,
            field=field,
            http_status=status.HTTP_409_CONFLICT,
        )


def ensure_profile_not_closed(profile, *, field="non_field", message=None):
    if profile.user.is_deleted:
        raise AccountLifecycleError(
            "account_closed",
            message or "This employee closed their VettamHR account. Their records are read-only.",
            field=field,
            http_status=status.HTTP_409_CONFLICT,
        )


def _force_logout(user_id):
    """Ask any open websocket for this user (chat / broadcast) to close."""
    try:
        from channels.layers import get_channel_layer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(f"user_{user_id}", {"type": "force_logout"})
    except Exception:
        logger.warning("Could not send force_logout to user %s", user_id, exc_info=True)


def _blacklist_all_tokens(user):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


# --------------------------------------------------------------------------- #
# Deletion                                                                     #
# --------------------------------------------------------------------------- #

def get_deletion_preview(user):
    profile = user.employee_profile
    active_records = (
        EmploymentRecord.objects.filter(employee=profile, status=EmploymentRecord.Status.ACTIVE)
        .select_related("company")
        .order_by("-start_date")
    )
    open_disputes = Dispute.objects.filter(employee=profile, status__in=OPEN_DISPUTE_STATUSES).count()
    return {
        "active_employments": [
            {
                "employment_record_id": record.id,
                "company_name": record.company.company_name,
                "designation": record.designation,
                "start_date": record.start_date,
            }
            for record in active_records
        ],
        "open_disputes_count": open_disputes,
        "retention": RETENTION_SUMMARY,
        "notice": (
            "Closing your account ends all active employments with the status \"Account closed\" "
            "and withdraws open disputes. Your employment history and reviews are kept as employment "
            "records and become read-only. To use VettamHR again you must register with the same NIN "
            "and wait for our team to approve your rejoin request."
        ),
    }


def delete_employee_account(*, user, password, reason=None):
    """Soft-delete an employee account and apply the retention rules."""
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if user.is_deleted:
            raise AccountLifecycleError(
                "account_already_closed",
                "This account has already been closed.",
                http_status=status.HTTP_409_CONFLICT,
            )
        if not password or not user.check_password(password):
            raise AccountLifecycleError("invalid_password", "Password is incorrect.", field="password")

        profile = EmployeeProfile.objects.select_for_update().get(user=user)
        now = timezone.now()
        today = timezone.localdate()

        # 1. Close active employments.
        active_records = list(
            EmploymentRecord.objects.select_for_update()
            .filter(employee=profile, status=EmploymentRecord.Status.ACTIVE)
            .select_related("company", "company__owner_user")
        )
        for record in active_records:
            record.status = EmploymentRecord.Status.ACCOUNT_CLOSED
            record.end_date = today
            record.save(update_fields=["status", "end_date", "updated_at"])

        # 2. Withdraw open disputes.
        open_disputes = Dispute.objects.filter(employee=profile, status__in=OPEN_DISPUTE_STATUSES)
        withdrawn_dispute_ids = list(open_disputes.values_list("id", flat=True))
        open_disputes.update(status=Dispute.Status.WITHDRAWN, updated_at=now)

        # 3. Retention: remove what is no longer needed.
        EmployeeBankDetail.objects.filter(employee=profile).delete()
        picture_name = profile.profile_picture.name if profile.profile_picture else None
        profile.profile_picture = None
        profile.gender = None
        profile.designation = None
        profile.industry = None
        profile.address = None
        profile.city = None
        profile.state = None
        profile.country = None
        profile.save()

        Notification.objects.filter(user=user).delete()
        try:
            from fcm_django.models import FCMDevice

            FCMDevice.objects.filter(user=user).delete()
        except Exception:
            logger.warning("Could not remove FCM devices for user %s", user.pk, exc_info=True)
        OTP.objects.filter(identifier=user.email, role=user.role).delete()

        # 4. Close the account itself. Email / phone stay on record (admin-only).
        previous_username = user.username
        user.username = f"deleted:{user.pk}:{uuid.uuid4().hex[:8]}"
        user.set_unusable_password()
        user.is_active = False
        user.account_status = User.AccountStatus.DELETED
        user.deleted_at = now
        user.updated_at = now
        user.save()

        _blacklist_all_tokens(user)

        EmployeeAccountEvent.objects.create(
            employee=profile,
            event=EmployeeAccountEvent.Event.DELETED,
            actor=user,
            reason=reason or None,
            metadata={
                "previous_username": previous_username,
                "closed_employment_record_ids": [r.id for r in active_records],
                "withdrawn_dispute_ids": withdrawn_dispute_ids,
            },
        )

        employee_name = profile.full_name
        email = user.email
        first_name = profile.first_name
        user_id = user.pk

        def _after_commit():
            if picture_name:
                try:
                    default_storage.delete(picture_name)
                except Exception:
                    logger.warning("Could not delete profile picture %s", picture_name, exc_info=True)
            for record in active_records:
                _notify_employer_account_closed(record, employee_name)
            try:
                emails.send_account_closed_confirmation(email=email, first_name=first_name, closed_at=now)
            except Exception:
                logger.exception("Account-closed confirmation email failed for user %s", user_id)
            _force_logout(user_id)

        transaction.on_commit(_after_commit)

    return profile


def _notify_employer_account_closed(record, employee_name):
    from api.notifications.services import notify_user

    company = record.company
    owner = company.owner_user
    try:
        notify_user(
            user=owner,
            title="Employee Account Closed",
            body=f"{employee_name} closed their VettamHR account. Their employment has been ended.",
            notification_type=Notification.NotificationType.EMPLOYEE_ACCOUNT_CLOSED,
            ref_id=record.id,
            data={
                "employee_id": record.employee_id,
                "employment_record_id": record.id,
                "employee_name": employee_name,
                "end_date": record.end_date.isoformat() if record.end_date else None,
            },
        )
    except Exception:
        logger.exception("Employer notification failed for record %s", record.id)
    try:
        emails.send_employee_account_closed_to_employer(
            email=owner.email,
            company_name=company.company_name,
            employee_name=employee_name,
            record=record,
        )
    except Exception:
        logger.exception("Employer account-closed email failed for record %s", record.id)


# --------------------------------------------------------------------------- #
# Rejoin                                                                       #
# --------------------------------------------------------------------------- #

def _mark_expired(rejoin_request, now=None):
    rejoin_request.status = EmployeeRejoinRequest.Status.EXPIRED
    rejoin_request.password_hash = ""
    rejoin_request.save(update_fields=["status", "password_hash", "updated_at"])
    EmployeeAccountEvent.objects.create(
        employee_id=rejoin_request.employee_id,
        event=EmployeeAccountEvent.Event.REJOIN_EXPIRED,
        metadata={"rejoin_request_id": rejoin_request.id},
    )


def _rejection_retry_after(rejoin_request):
    decided_at = rejoin_request.reviewed_at or rejoin_request.updated_at
    return decided_at + timedelta(days=_cooldown_days())


def _ensure_can_submit(profile, now):
    pending = profile.rejoin_requests.filter(status=EmployeeRejoinRequest.Status.PENDING).first()
    if pending and pending.expires_at <= now:
        _mark_expired(pending, now)
        pending = None
    if pending:
        raise AccountLifecycleError(
            "rejoin_pending",
            (
                "A rejoin request for this account is already under review (submitted on "
                f"{_fmt_date(pending.created_at)}). You'll receive an email once it has been reviewed."
            ),
            field="nin_number",
            http_status=status.HTTP_409_CONFLICT,
            extra={"submitted_at": pending.created_at.isoformat()},
        )

    last_rejected = (
        profile.rejoin_requests.filter(status=EmployeeRejoinRequest.Status.REJECTED)
        .order_by("-reviewed_at", "-id")
        .first()
    )
    if last_rejected:
        retry_after = _rejection_retry_after(last_rejected)
        if now < retry_after:
            raise AccountLifecycleError(
                "rejoin_cooldown",
                (
                    "Your previous rejoin request was declined on "
                    f"{_fmt_date(last_rejected.reviewed_at)}. You can submit a new request after "
                    f"{_fmt_date(retry_after)}."
                ),
                field="nin_number",
                http_status=status.HTTP_429_TOO_MANY_REQUESTS,
                extra={"retry_after": retry_after.isoformat()},
            )


def submit_rejoin_request(*, profile, data, otp=None):
    """
    Create a rejoin request for a closed account. `data` is the validated
    employee-registration payload (email, phone_number, password, names, ...).
    """
    now = timezone.now()
    try:
        with transaction.atomic():
            profile = EmployeeProfile.objects.select_for_update().select_related("user").get(pk=profile.pk)
            if not profile.user.is_deleted:
                raise AccountLifecycleError(
                    "nin_exists",
                    "This NIN already exists. Please enter a unique NIN number.",
                    field="nin_number",
                )
            _ensure_can_submit(profile, now)

            rejoin_request = EmployeeRejoinRequest.objects.create(
                employee=profile,
                email=data["email"],
                phone_number=data["phone_number"],
                first_name=data["first_name"],
                last_name=data["last_name"],
                date_of_birth=data.get("date_of_birth"),
                designation=data.get("designation"),
                industry=data.get("industry"),
                profile_picture=data.get("profile_picture"),
                password_hash=make_password(data["password"]),
                expires_at=now + timedelta(days=_expiry_days()),
            )
            if otp is not None:
                otp.token_used = True
                otp.save(update_fields=["token_used"])

            EmployeeAccountEvent.objects.create(
                employee=profile,
                event=EmployeeAccountEvent.Event.REJOIN_REQUESTED,
                metadata={"rejoin_request_id": rejoin_request.id, "email": rejoin_request.email},
            )
            transaction.on_commit(lambda: _after_rejoin_submitted(rejoin_request))
    except IntegrityError:
        # Lost a race against a concurrent submission for the same profile.
        raise AccountLifecycleError(
            "rejoin_pending",
            "A rejoin request for this account is already under review. You'll receive an email once it has been reviewed.",
            field="nin_number",
            http_status=status.HTTP_409_CONFLICT,
        )
    return rejoin_request


def _after_rejoin_submitted(rejoin_request):
    from api.admins.models import AdminProfile
    from api.notifications.services import notify_user

    try:
        emails.send_rejoin_request_received(rejoin_request=rejoin_request)
    except Exception:
        logger.exception("Rejoin-received email failed for request %s", rejoin_request.id)

    reviewers = User.objects.filter(
        role=User.Role.ADMIN,
        is_active=True,
        admin_profile__is_active=True,
        admin_profile__admin_role__in=[AdminProfile.AdminRole.SUPER_ADMIN, AdminProfile.AdminRole.ADMIN],
    )
    for admin_user in reviewers:
        try:
            notify_user(
                user=admin_user,
                title="New Rejoin Request",
                body=(
                    f"{rejoin_request.first_name} {rejoin_request.last_name} requested to rejoin VettamHR "
                    "with the NIN of a closed account."
                ),
                notification_type=Notification.NotificationType.REJOIN_REQUESTED,
                ref_id=rejoin_request.id,
                data={"rejoin_request_id": rejoin_request.id, "employee_id": rejoin_request.employee_id},
            )
        except Exception:
            logger.exception("Admin rejoin notification failed for admin %s", admin_user.id)


def _lock_pending_request(request_id):
    rejoin_request = (
        EmployeeRejoinRequest.objects.select_for_update()
        .select_related("employee", "employee__user")
        .get(pk=request_id)
    )
    if rejoin_request.status != EmployeeRejoinRequest.Status.PENDING:
        raise AccountLifecycleError(
            "rejoin_not_pending",
            f"This rejoin request has already been {rejoin_request.get_status_display().lower()}.",
            http_status=status.HTTP_409_CONFLICT,
        )
    return rejoin_request


def approve_rejoin_request(*, request_id, admin_user):
    """Restore the closed account with the details from the rejoin request."""
    expired = False
    with transaction.atomic():
        rejoin_request = _lock_pending_request(request_id)
        now = timezone.now()
        if rejoin_request.expires_at <= now:
            _mark_expired(rejoin_request, now)
            expired = True
        else:
            user = User.objects.select_for_update().get(pk=rejoin_request.employee.user_id)
            if not user.is_deleted:
                raise AccountLifecycleError(
                    "account_not_closed",
                    "This employee account is no longer closed, so the request cannot be approved.",
                    http_status=status.HTTP_409_CONFLICT,
                )

            others = User.objects.active_identity().filter(role=User.Role.EMPLOYEE).exclude(pk=user.pk)
            if others.filter(email=rejoin_request.email).exists():
                raise AccountLifecycleError(
                    "email_taken",
                    "The email on this request is now used by another account. Reject the request with a reason.",
                    field="email",
                    http_status=status.HTTP_409_CONFLICT,
                )
            if others.filter(phone_number=rejoin_request.phone_number).exists():
                raise AccountLifecycleError(
                    "phone_taken",
                    "The phone number on this request is now used by another account. Reject the request with a reason.",
                    field="phone_number",
                    http_status=status.HTTP_409_CONFLICT,
                )

            user.email = rejoin_request.email
            user.username = User.generate_username(rejoin_request.email, User.Role.EMPLOYEE)
            user.phone_number = rejoin_request.phone_number
            user.password = rejoin_request.password_hash
            user.is_active = True
            user.is_verified = True
            user.account_status = User.AccountStatus.ACTIVE
            user.deleted_at = None
            user.updated_at = now
            user.save()

            profile = rejoin_request.employee
            profile.first_name = rejoin_request.first_name
            profile.last_name = rejoin_request.last_name
            profile.date_of_birth = rejoin_request.date_of_birth
            profile.designation = rejoin_request.designation
            profile.industry = rejoin_request.industry
            if rejoin_request.profile_picture:
                profile.profile_picture.name = rejoin_request.profile_picture.name
            profile.save()

            # The account is open again, so "employee closed their account"
            # notifications about this person no longer apply.
            Notification.objects.filter(
                notification_type=Notification.NotificationType.EMPLOYEE_ACCOUNT_CLOSED,
                data__employee_id=profile.id,
            ).delete()

            rejoin_request.status = EmployeeRejoinRequest.Status.APPROVED
            rejoin_request.reviewed_by = admin_user
            rejoin_request.reviewed_at = now
            rejoin_request.password_hash = ""
            rejoin_request.save()

            EmployeeAccountEvent.objects.create(
                employee=profile,
                event=EmployeeAccountEvent.Event.REJOIN_APPROVED,
                actor=admin_user,
                metadata={"rejoin_request_id": rejoin_request.id},
            )
            transaction.on_commit(lambda: _safe_email(emails.send_rejoin_request_approved, rejoin_request=rejoin_request))

    if expired:
        raise AccountLifecycleError(
            "rejoin_expired",
            "This rejoin request has expired. The applicant can submit a new request.",
            http_status=status.HTTP_409_CONFLICT,
        )
    return rejoin_request


def reject_rejoin_request(*, request_id, admin_user, reason):
    reason = (reason or "").strip()
    if not reason:
        raise AccountLifecycleError("reason_required", "A rejection reason is required.", field="reason")

    with transaction.atomic():
        rejoin_request = _lock_pending_request(request_id)
        now = timezone.now()
        rejoin_request.status = EmployeeRejoinRequest.Status.REJECTED
        rejoin_request.reviewed_by = admin_user
        rejoin_request.reviewed_at = now
        rejoin_request.rejection_reason = reason
        rejoin_request.password_hash = ""
        rejoin_request.save()

        EmployeeAccountEvent.objects.create(
            employee=rejoin_request.employee,
            event=EmployeeAccountEvent.Event.REJOIN_REJECTED,
            actor=admin_user,
            reason=reason,
            metadata={"rejoin_request_id": rejoin_request.id},
        )
        retry_after = _rejection_retry_after(rejoin_request)
        transaction.on_commit(
            lambda: _safe_email(
                emails.send_rejoin_request_rejected,
                rejoin_request=rejoin_request,
                retry_after=retry_after,
            )
        )
    return rejoin_request


def expire_stale_rejoin_requests():
    """Mark pending requests past `expires_at` as expired. Returns the number expired."""
    now = timezone.now()
    count = 0
    stale_ids = list(
        EmployeeRejoinRequest.objects.filter(
            status=EmployeeRejoinRequest.Status.PENDING, expires_at__lte=now
        ).values_list("id", flat=True)
    )
    for request_id in stale_ids:
        with transaction.atomic():
            rejoin_request = EmployeeRejoinRequest.objects.select_for_update().get(pk=request_id)
            if rejoin_request.status == EmployeeRejoinRequest.Status.PENDING and rejoin_request.expires_at <= now:
                _mark_expired(rejoin_request, now)
                count += 1
    return count


def get_rejoin_login_error(email, password):
    """
    If a login failed because the person's rejoin request is still under review,
    return a specific message (only when the password matches the request).
    """
    pending = (
        EmployeeRejoinRequest.objects.filter(email=email, status=EmployeeRejoinRequest.Status.PENDING)
        .order_by("-created_at")
        .first()
    )
    if pending and pending.password_hash and check_password(password, pending.password_hash):
        return AccountLifecycleError(
            "rejoin_pending",
            "Your rejoin request is under review. You'll be able to log in once it's approved.",
            field="credentials",
        )
    return None


def _safe_email(func, **kwargs):
    try:
        func(**kwargs)
    except Exception:
        logger.exception("Account lifecycle email %s failed", getattr(func, "__name__", func))
