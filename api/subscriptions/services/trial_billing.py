"""
Trial and recurring billing processors for subscriptions that rely on
Paystack reusable authorization codes.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db import models
from django.utils import timezone

from api.notifications.models import Notification
from api.notifications.services import notify_user
from api.subscriptions.models import (
    CompanySubscription,
    PaymentTransaction,
    SubscriptionHistory,
)
from api.subscriptions.paystack import PaystackService

logger = logging.getLogger(__name__)


@dataclass
class TrialBillingProcessResult:
    trial_due_found: int = 0
    trial_charged_successfully: int = 0
    trial_charge_failed: int = 0
    renewal_due_found: int = 0
    renewals_charged_successfully: int = 0
    renewals_charge_failed: int = 0
    reminders_sent: int = 0
    errors: list = field(default_factory=list)


def _get_owner_user(subscription: CompanySubscription):
    return getattr(subscription.company, "owner_user", None)


def _get_billing_email(subscription: CompanySubscription) -> str:
    owner = _get_owner_user(subscription)
    if owner and getattr(owner, "email", None):
        return owner.email
    return getattr(subscription.company, "business_email", "")


def _create_reference(prefix: str, company_id: int) -> str:
    return f"{prefix}-{company_id}-{uuid.uuid4().hex[:12].upper()}"


def _safe_notify(*, subscription: CompanySubscription, notification_type: str, title: str, body: str, data: dict, is_priority: bool = True):
    owner = _get_owner_user(subscription)
    if not owner:
        return

    notify_user(
        user=owner,
        title=title,
        body=body,
        notification_type=notification_type,
        ref_id=subscription.id,
        data=data,
        is_priority=is_priority,
    )


def _send_trial_countdown_reminders(result: TrialBillingProcessResult) -> None:
    now = timezone.now()
    for days_left in (7, 3, 1):
        target_date = (now + timedelta(days=days_left)).date()
        subscriptions = CompanySubscription.objects.filter(
            status=CompanySubscription.SubscriptionStatus.TRIAL,
            is_trial=True,
            trial_ends_at__date=target_date,
        ).select_related("company", "company__owner_user", "plan")

        for subscription in subscriptions:
            owner = _get_owner_user(subscription)
            if not owner:
                continue

            event_key = f"trial_ending_{days_left}"
            already_sent = Notification.objects.filter(
                user=owner,
                notification_type=Notification.NotificationType.TRIAL_ENDING,
                ref_id=subscription.id,
                data__event_key=event_key,
            ).exists()
            if already_sent:
                continue

            _safe_notify(
                subscription=subscription,
                notification_type=Notification.NotificationType.TRIAL_ENDING,
                title=f"Your trial ends in {days_left} day{'s' if days_left != 1 else ''}",
                body=(
                    f"Your {subscription.plan.name if subscription.plan else 'current'} trial expires on "
                    f"{subscription.trial_ends_at.date() if subscription.trial_ends_at else 'soon'}. "
                    "Your saved card will be charged automatically unless you cancel before then."
                ),
                data={
                    "event": "trial_ending",
                    "event_key": event_key,
                    "days_left": days_left,
                    "trial_ends_at": subscription.trial_ends_at.isoformat() if subscription.trial_ends_at else None,
                },
            )
            result.reminders_sent += 1


def _mark_trial_expired_once(subscription: CompanySubscription) -> None:
    owner = _get_owner_user(subscription)
    if not owner:
        return

    event_key = "trial_expired"
    already_sent = Notification.objects.filter(
        user=owner,
        notification_type=Notification.NotificationType.TRIAL_EXPIRED,
        ref_id=subscription.id,
        data__event_key=event_key,
    ).exists()
    if already_sent:
        return

    _safe_notify(
        subscription=subscription,
        notification_type=Notification.NotificationType.TRIAL_EXPIRED,
        title="Your free trial has ended",
        body="Your trial has ended. We are now processing your first subscription payment.",
        data={
            "event": "trial_expired",
            "event_key": event_key,
            "trial_ends_at": subscription.trial_ends_at.isoformat() if subscription.trial_ends_at else None,
        },
    )


def _charge_trial_subscription(subscription: CompanySubscription, *, paystack_service: PaystackService, retry_limit: int, retry_interval_hours: int, now) -> tuple[bool, str]:
    if not subscription.plan:
        return False, "No plan configured on subscription"

    email = _get_billing_email(subscription)
    if not email:
        return False, "No billing email available"

    if not subscription.authorization_code:
        return False, "No reusable authorization code saved"

    reference = _create_reference("TRIAL-CHARGE", subscription.company_id)
    txn = PaymentTransaction.objects.create(
        reference=reference,
        company=subscription.company,
        subscription=subscription,
        plan=subscription.plan,
        amount=subscription.plan.price,
        status=PaymentTransaction.TransactionStatus.PENDING,
        transaction_type=PaymentTransaction.TransactionType.FIRST_TRIAL_PAYMENT,
    )

    response = paystack_service.charge_saved_authorization(
        authorization_code=subscription.authorization_code,
        email=email,
        amount_naira=subscription.plan.price,
        reference=reference,
        metadata={
            "purpose": "first_trial_payment",
            "company_id": subscription.company_id,
            "subscription_id": subscription.id,
            "plan_id": subscription.plan_id,
        },
    )

    is_success = bool(response.get("status")) and response.get("data", {}).get("status") == "success"

    if is_success:
        txn.status = PaymentTransaction.TransactionStatus.SUCCESS
        txn.paystack_response = response.get("data")
        txn.save(update_fields=["status", "paystack_response", "updated_at"])

        subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
        subscription.clear_trial_state()
        subscription.last_payment_date = now
        subscription.next_payment_date = subscription.plan.compute_next_payment_date(from_date=now)
        subscription.next_billing_date = subscription.next_payment_date
        subscription.end_date = subscription.next_payment_date
        subscription.save(
            update_fields=[
                "status",
                "is_trial",
                "trial_started_at",
                "trial_ends_at",
                "last_payment_date",
                "trial_charge_retry_count",
                "next_trial_charge_retry_at",
                "next_payment_date",
                "next_billing_date",
                "end_date",
                "updated_at",
            ]
        )

        SubscriptionHistory.objects.create(
            subscription=subscription,
            change_type=SubscriptionHistory.ChangeType.RENEWED,
            previous_plan=subscription.plan,
            new_plan=subscription.plan,
            transaction=txn,
            reason="First payment captured after trial expiration",
            metadata={"event": "first_trial_payment"},
        )

        _safe_notify(
            subscription=subscription,
            notification_type=Notification.NotificationType.TRIAL_PAYMENT_SUCCESS,
            title="Trial converted successfully",
            body=f"Your first payment was successful. Your {subscription.plan.name} subscription is now active.",
            data={
                "event": "trial_payment_success",
                "reference": reference,
                "amount": str(subscription.plan.price),
                "next_billing_date": subscription.next_billing_date.isoformat() if subscription.next_billing_date else None,
            },
        )
        return True, ""

    txn.status = PaymentTransaction.TransactionStatus.FAILED
    txn.paystack_response = response
    txn.transaction_type = PaymentTransaction.TransactionType.FAILED_PAYMENT
    txn.save(update_fields=["status", "paystack_response", "transaction_type", "updated_at"])

    next_retry_count = subscription.trial_charge_retry_count + 1
    subscription.trial_charge_retry_count = next_retry_count

    if next_retry_count >= retry_limit:
        subscription.status = CompanySubscription.SubscriptionStatus.ATTENTION
        subscription.next_trial_charge_retry_at = None
        outcome = "retry_limit_exhausted"
    else:
        subscription.status = CompanySubscription.SubscriptionStatus.PAYMENT_FAILED
        subscription.next_trial_charge_retry_at = now + timedelta(hours=retry_interval_hours)
        outcome = "retry_scheduled"

    subscription.save(update_fields=["status", "trial_charge_retry_count", "next_trial_charge_retry_at", "updated_at"])

    _safe_notify(
        subscription=subscription,
        notification_type=Notification.NotificationType.TRIAL_PAYMENT_FAILED,
        title="We could not charge your saved card",
        body="Your first trial payment failed. Please update your payment method to avoid service interruption.",
        data={
            "event": "trial_payment_failed",
            "reference": reference,
            "attempt": next_retry_count,
            "retry_limit": retry_limit,
            "next_retry_at": subscription.next_trial_charge_retry_at.isoformat() if subscription.next_trial_charge_retry_at else None,
            "outcome": outcome,
        },
        is_priority=True,
    )
    return False, response.get("message") or "Charge authorization failed"


def _charge_active_renewal(subscription: CompanySubscription, *, paystack_service: PaystackService, now) -> tuple[bool, str]:
    if not subscription.plan:
        return False, "No plan configured on subscription"

    email = _get_billing_email(subscription)
    if not email:
        return False, "No billing email available"

    if not subscription.authorization_code:
        return False, "No reusable authorization code saved"

    reference = _create_reference("RENEWAL", subscription.company_id)
    txn = PaymentTransaction.objects.create(
        reference=reference,
        company=subscription.company,
        subscription=subscription,
        plan=subscription.plan,
        amount=subscription.plan.price,
        status=PaymentTransaction.TransactionStatus.PENDING,
        transaction_type=PaymentTransaction.TransactionType.RENEWAL,
    )

    response = paystack_service.charge_saved_authorization(
        authorization_code=subscription.authorization_code,
        email=email,
        amount_naira=subscription.plan.price,
        reference=reference,
        metadata={
            "purpose": "renewal",
            "company_id": subscription.company_id,
            "subscription_id": subscription.id,
            "plan_id": subscription.plan_id,
        },
    )

    is_success = bool(response.get("status")) and response.get("data", {}).get("status") == "success"
    if is_success:
        txn.status = PaymentTransaction.TransactionStatus.SUCCESS
        txn.paystack_response = response.get("data")
        txn.save(update_fields=["status", "paystack_response", "updated_at"])

        subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
        subscription.last_payment_date = now
        subscription.next_payment_date = subscription.plan.compute_next_payment_date(from_date=now)
        subscription.next_billing_date = subscription.next_payment_date
        subscription.end_date = subscription.next_payment_date
        subscription.save(update_fields=["status", "last_payment_date", "next_payment_date", "next_billing_date", "end_date", "updated_at"])

        SubscriptionHistory.objects.create(
            subscription=subscription,
            change_type=SubscriptionHistory.ChangeType.RENEWED,
            previous_plan=subscription.plan,
            new_plan=subscription.plan,
            transaction=txn,
            reason="Automatic recurring renewal charged via reusable authorization",
            metadata={"event": "renewal"},
        )
        return True, ""

    txn.status = PaymentTransaction.TransactionStatus.FAILED
    txn.paystack_response = response
    txn.transaction_type = PaymentTransaction.TransactionType.FAILED_PAYMENT
    txn.save(update_fields=["status", "paystack_response", "transaction_type", "updated_at"])

    subscription.status = CompanySubscription.SubscriptionStatus.ATTENTION
    subscription.save(update_fields=["status", "updated_at"])

    _safe_notify(
        subscription=subscription,
        notification_type=Notification.NotificationType.TRIAL_PAYMENT_FAILED,
        title="Subscription renewal payment failed",
        body="We could not process your automatic renewal payment. Please update your payment method.",
        data={
            "event": "renewal_payment_failed",
            "reference": reference,
            "amount": str(subscription.plan.price),
        },
        is_priority=True,
    )

    return False, response.get("message") or "Renewal charge authorization failed"


def process_trial_and_authorization_renewals() -> TrialBillingProcessResult:
    """
    Process trial expirations and subsequent recurring renewals for subscriptions
    that use Paystack reusable authorizations.
    """
    result = TrialBillingProcessResult()
    now = timezone.now()

    retry_limit = int(getattr(settings, "TRIAL_PAYMENT_RETRY_LIMIT", 3))
    retry_interval_hours = int(getattr(settings, "TRIAL_PAYMENT_RETRY_INTERVAL_HOURS", 24))

    _send_trial_countdown_reminders(result)

    paystack_service = PaystackService()

    trial_due = CompanySubscription.objects.filter(
        is_trial=True,
        status__in=[
            CompanySubscription.SubscriptionStatus.TRIAL,
            CompanySubscription.SubscriptionStatus.PAYMENT_FAILED,
        ],
        trial_ends_at__isnull=False,
        trial_ends_at__lte=now,
    ).filter(
        models.Q(next_trial_charge_retry_at__isnull=True) | models.Q(next_trial_charge_retry_at__lte=now)
    ).select_related("company", "company__owner_user", "plan")

    result.trial_due_found = trial_due.count()

    for row in trial_due:
        try:
            with transaction.atomic():
                subscription = CompanySubscription.objects.select_for_update(of=("self",)).select_related(
                    "company", "company__owner_user", "plan"
                ).get(id=row.id)

                if subscription.status == CompanySubscription.SubscriptionStatus.CANCELLED:
                    continue

                _mark_trial_expired_once(subscription)
                success, error = _charge_trial_subscription(
                    subscription,
                    paystack_service=paystack_service,
                    retry_limit=retry_limit,
                    retry_interval_hours=retry_interval_hours,
                    now=now,
                )
                if success:
                    result.trial_charged_successfully += 1
                else:
                    result.trial_charge_failed += 1
                    if error:
                        result.errors.append({
                            "subscription_id": subscription.id,
                            "company_id": subscription.company_id,
                            "stage": "first_trial_payment",
                            "error": error,
                        })
        except Exception as exc:
            logger.exception("Error processing trial charge for subscription %s", row.id)
            result.trial_charge_failed += 1
            result.errors.append(
                {
                    "subscription_id": row.id,
                    "company_id": row.company_id,
                    "stage": "first_trial_payment",
                    "error": str(exc),
                }
            )

    renewals_due = CompanySubscription.objects.filter(
        status=CompanySubscription.SubscriptionStatus.ACTIVE,
        is_trial=False,
        authorization_code__isnull=False,
        authorization_code__gt="",
        next_billing_date__isnull=False,
        next_billing_date__lte=now,
    ).select_related("company", "company__owner_user", "plan")

    result.renewal_due_found = renewals_due.count()

    for row in renewals_due:
        try:
            with transaction.atomic():
                subscription = CompanySubscription.objects.select_for_update(of=("self",)).select_related(
                    "company", "company__owner_user", "plan"
                ).get(id=row.id)

                if subscription.status != CompanySubscription.SubscriptionStatus.ACTIVE:
                    continue

                success, error = _charge_active_renewal(
                    subscription,
                    paystack_service=paystack_service,
                    now=now,
                )
                if success:
                    result.renewals_charged_successfully += 1
                else:
                    result.renewals_charge_failed += 1
                    if error:
                        result.errors.append({
                            "subscription_id": subscription.id,
                            "company_id": subscription.company_id,
                            "stage": "renewal",
                            "error": error,
                        })
        except Exception as exc:
            logger.exception("Error processing renewal charge for subscription %s", row.id)
            result.renewals_charge_failed += 1
            result.errors.append(
                {
                    "subscription_id": row.id,
                    "company_id": row.company_id,
                    "stage": "renewal",
                    "error": str(exc),
                }
            )

    return result
