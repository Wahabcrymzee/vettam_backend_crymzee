"""
Centralized service for handling subscription plan changes (upgrade / downgrade /
lateral switch).

This module is the single source of truth for:
- Deciding whether a requested plan change is an upgrade, downgrade, or lateral move
  (delegates to `SubscriptionPlan.compare_to()`)
- Enforcing business-rule guards (employee limits, duplicate plan, in-flight payments)
- Preventing race conditions via row-level locking (`select_for_update`)
- Creating the correct `PaymentTransaction` + `SubscriptionHistory` records

Both `CompanySubscriptionViewSet.upgrade()` and any future callers (e.g. admin tools,
background jobs) should go through `change_subscription_plan()` instead of
re-implementing this logic, so there is exactly one code path to reason about and test.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Optional

from django.db import transaction
from django.utils import timezone
from django.conf import settings

from api.subscriptions.models import (
    CompanySubscription,
    PaymentTransaction,
    SubscriptionHistory,
    SubscriptionPlan,
)
from api.subscriptions.paystack import PaystackService

logger = logging.getLogger(__name__)

# Payment attempts that never complete (user abandons checkout) are marked ABANDONED
# after this window so they stop blocking new attempts and stop cluttering "in-flight" checks.
# Can be lowered via SUBSCRIPTION_PENDING_PAYMENT_TIMEOUT_MINUTES in settings/.env.
STALE_PENDING_WINDOW_MINUTES = getattr(
    settings,
    "SUBSCRIPTION_PENDING_PAYMENT_TIMEOUT_MINUTES",
    30,
)


class PlanChangeError(Exception):
    """
    Raised for any business-rule violation while processing a plan change request.
    `code` is a stable machine-readable identifier the API layer can map to an HTTP response.
    """

    def __init__(self, code: str, message: str, extra: Optional[dict] = None, http_status: int = 400):
        self.code = code
        self.message = message
        self.extra = extra or {}
        self.http_status = http_status
        super().__init__(message)


@dataclass
class PlanChangeResult:
    """Outcome of a successful plan change request, ready to be serialized by the view."""
    action: str  # "upgrade" | "downgrade" | "lateral"
    payload: dict = field(default_factory=dict)


def _expire_stale_pending_transactions(subscription: CompanySubscription) -> None:
    """Mark old, never-completed payment attempts as ABANDONED so they don't linger forever."""
    cutoff = timezone.now() - timedelta(minutes=STALE_PENDING_WINDOW_MINUTES)
    PaymentTransaction.objects.filter(
        subscription=subscription,
        status=PaymentTransaction.TransactionStatus.PENDING,
        created_at__lt=cutoff,
    ).update(status=PaymentTransaction.TransactionStatus.ABANDONED)


def _guard_no_duplicate_in_flight_payment(subscription: CompanySubscription, new_plan: SubscriptionPlan) -> None:
    """
    Block double-submit: reject a new upgrade request if there is already ANY
    unresolved upgrade payment attempt for this subscription — regardless of which
    plan it targets. This prevents a user from opening two checkout attempts for
    different plans (e.g. clicking "Upgrade to Enterprise", then before completing
    payment, clicking "Upgrade to Professional") which could otherwise both resolve
    via webhook and race each other.
    """
    in_flight = PaymentTransaction.objects.filter(
        subscription=subscription,
        status=PaymentTransaction.TransactionStatus.PENDING,
        transaction_type=PaymentTransaction.TransactionType.UPGRADE,
    ).first()
    if in_flight:
        raise PlanChangeError(
            code="payment_in_progress",
            message=(
                f"A payment for {in_flight.plan.name if in_flight.plan else 'a plan change'} is already "
                f"in progress. Please complete it, or wait up to {STALE_PENDING_WINDOW_MINUTES} minutes "
                f"for it to expire before retrying."
            ),
            http_status=409,
        )



def _guard_employee_limit(subscription: CompanySubscription, new_plan: SubscriptionPlan) -> None:
    """Block moves that would strand a company over the target plan's employee capacity."""
    if new_plan.max_employees and new_plan.max_employees < subscription.current_employee_count:
        employees_to_remove = subscription.current_employee_count - new_plan.max_employees
        raise PlanChangeError(
            code="employee_limit_exceeded",
            message=(
                f"You currently have {subscription.current_employee_count} employees, but the "
                f"{new_plan.name} plan allows a maximum of {new_plan.max_employees}. "
                f"Please remove at least {employees_to_remove} employee(s) before switching, then try again."
            ),
            extra={
                "current_employee_count": subscription.current_employee_count,
                "target_plan": new_plan.name,
                "target_plan_max_employees": new_plan.max_employees,
                "employees_to_remove": employees_to_remove,
            },
        )


def _guard_promotional_capacity(subscription: CompanySubscription, new_plan: SubscriptionPlan) -> None:
    """Block switching into promotional plans once global cap is reached."""
    if new_plan.plan_type != SubscriptionPlan.PlanType.PROMOTIONAL:
        return

    if SubscriptionPlan.can_company_subscribe_promotional(subscription.company_id):
        return

    taken = SubscriptionPlan.get_promotional_taken_count()
    limit = SubscriptionPlan.get_promotional_limit()
    raise PlanChangeError(
        code="promotional_limit_reached",
        message="Promotional plan is no longer available. Limit has been reached.",
        extra={
            "promotional_subscriptions_taken": taken,
            "promotional_max_subscriptions": limit,
            "promotional_remaining_slots": max(limit - taken, 0),
        },
        http_status=400,
    )


def change_subscription_plan(
    *,
    subscription_id: int,
    new_plan: SubscriptionPlan,
    user,
    callback_url: Optional[str] = None,
) -> PlanChangeResult:
    """
    Entry point for all plan-change requests (upgrade, downgrade, lateral switch).

    Wraps the whole decision + mutation in a single row-locked atomic transaction so
    that two concurrent requests for the same subscription can never race each other
    (e.g. double-clicking "Upgrade", or a webhook arriving mid-request).

    Raises `PlanChangeError` for any business-rule violation; the caller (view) is
    responsible for translating that into an HTTP response.
    """
    with transaction.atomic():
        subscription = (
            CompanySubscription.objects.select_for_update()
            .select_related("company")
            .get(id=subscription_id)
        )
        current_plan = subscription.plan

        if not current_plan:
            raise PlanChangeError("no_active_plan", "No active plan found on this subscription.")

        if new_plan.id == current_plan.id:
            raise PlanChangeError(
                "already_subscribed",
                f"You are already subscribed to {current_plan.name}. No changes needed.",
            )

        _guard_employee_limit(subscription, new_plan)
        _guard_promotional_capacity(subscription, new_plan)
        _expire_stale_pending_transactions(subscription)

        decision = new_plan.compare_to(current_plan)

        if decision == SubscriptionPlan.PlanChangeType.UPGRADE:
            return _process_upgrade(subscription, current_plan, new_plan, user, callback_url)
        if decision == SubscriptionPlan.PlanChangeType.DOWNGRADE:
            return _process_downgrade(subscription, current_plan, new_plan, user)
        if decision == SubscriptionPlan.PlanChangeType.LATERAL:
            return _process_lateral_switch(subscription, current_plan, new_plan, user)

        # Unreachable: compare_to() always returns one of the three types above.
        raise PlanChangeError(
            "invalid_plan_change",
            "Unable to determine the plan change type. Please contact support.",
        )


def _process_upgrade(subscription, current_plan, new_plan, user, callback_url) -> PlanChangeResult:
    """Upgrades require immediate payment; the plan only changes once Paystack confirms it (webhook)."""
    _guard_no_duplicate_in_flight_payment(subscription, new_plan)

    paystack_service = PaystackService()
    reference = f"UPGRADE-{subscription.company_id}-{uuid.uuid4().hex[:12].upper()}"

    payment_transaction = PaymentTransaction.objects.create(
        reference=reference,
        company=subscription.company,
        subscription=subscription,
        plan=new_plan,
        amount=new_plan.price,
        transaction_type=PaymentTransaction.TransactionType.UPGRADE,
        initiated_by=user,
    )

    payment_response = paystack_service.initialize_subscription_payment(
        company=subscription.company,
        plan=new_plan,
        user_email=user.email,
        reference=reference,
        callback_url=callback_url,
        use_plan=False,  # one-time payment, not a recurring Paystack plan subscription
    )

    if not payment_response.get("status"):
        payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
        payment_transaction.save()
        logger.warning(
            "Paystack initialization failed for upgrade reference=%s company=%s: %s",
            reference, subscription.company_id, payment_response.get("message"),
        )
        raise PlanChangeError(
            "payment_initialization_failed",
            "Payment initialization failed. Please try again.",
            http_status=502,
        )

    return PlanChangeResult(
        action="upgrade",
        payload={
            "access_code": payment_response["data"]["access_code"],
            "authorization_url": payment_response["data"]["authorization_url"],
            "reference": reference,
            "message": f"Payment initialized for {new_plan.name}",
        },
    )


def _process_downgrade(subscription, current_plan, new_plan, user) -> PlanChangeResult:
    """Downgrades never require payment - they're scheduled for the end of the current billing cycle."""
    scheduled_date = subscription.next_payment_date or current_plan.compute_next_payment_date()
    if scheduled_date is None:
        # Current plan is Free (shouldn't normally happen for a "downgrade" path, but be safe).
        scheduled_date = timezone.now()

    if subscription.has_pending_downgrade():
        subscription.cancel_scheduled_downgrade()

    subscription.schedule_downgrade(new_plan, scheduled_date)

    reference = f"SCHEDULED-DOWNGRADE-{subscription.company_id}-{uuid.uuid4().hex[:12].upper()}"
    PaymentTransaction.objects.create(
        reference=reference,
        company=subscription.company,
        subscription=subscription,
        plan=new_plan,
        amount=new_plan.price,
        transaction_type=PaymentTransaction.TransactionType.SCHEDULED_DOWNGRADE,
        status=PaymentTransaction.TransactionStatus.SUCCESS,  # no payment required
        initiated_by=user,
    )

    SubscriptionHistory.objects.create(
        subscription=subscription,
        change_type=SubscriptionHistory.ChangeType.DOWNGRADED,
        previous_plan=current_plan,
        new_plan=new_plan,
        changed_by=user,
        reason=f'Downgrade to {new_plan.name} scheduled for {scheduled_date.strftime("%B %d, %Y")}',
    )

    return PlanChangeResult(
        action="downgrade",
        payload={
            "message": (
                f"Downgrade to {new_plan.name} has been scheduled for {scheduled_date.strftime('%B %d, %Y')}. "
                f"Your current plan ({current_plan.name}) will remain active until then."
            ),
            "scheduled_date": scheduled_date.isoformat(),
            "current_plan": current_plan.name,
            "target_plan": new_plan.name,
        },
    )


def _process_lateral_switch(subscription, current_plan, new_plan, user) -> PlanChangeResult:
    """
    Same tier, same price, different billing interval (e.g. Enterprise 6-Month ->
    Enterprise 6-Month with a promo code swap, or identical-priced variants).
    No charge; applied immediately.
    """
    # A lateral move is a fresh decision, so any pending downgrade is no longer relevant.
    if subscription.has_pending_downgrade():
        subscription.cancel_scheduled_downgrade()

    reference = f"PLAN-SWITCH-{subscription.company_id}-{uuid.uuid4().hex[:12].upper()}"
    PaymentTransaction.objects.create(
        reference=reference,
        company=subscription.company,
        subscription=subscription,
        plan=new_plan,
        amount=Decimal("0.00"),
        transaction_type=PaymentTransaction.TransactionType.PLAN_SWITCH,
        status=PaymentTransaction.TransactionStatus.SUCCESS,
        initiated_by=user,
    )

    subscription.plan = new_plan
    subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
    subscription.clear_trial_state()
    subscription.start_date = timezone.now()
    subscription.next_payment_date = new_plan.compute_next_payment_date()
    subscription.next_billing_date = subscription.next_payment_date
    subscription.end_date = subscription.next_payment_date
    subscription.save()

    SubscriptionHistory.objects.create(
        subscription=subscription,
        change_type=SubscriptionHistory.ChangeType.CHANGED,
        previous_plan=current_plan,
        new_plan=new_plan,
        changed_by=user,
        reason=f"Plan switched from {current_plan.name} to {new_plan.name} (same tier, no additional charge)",
    )

    return PlanChangeResult(
        action="lateral",
        payload={
            "message": f"Successfully switched to {new_plan.name}. Your new billing cycle starts immediately.",
            "current_plan": new_plan.name,
            "billing_interval": new_plan.get_billing_interval_display(),
            "next_payment_date": (
                subscription.next_payment_date.isoformat() if subscription.next_payment_date else None
            ),
        },
    )
