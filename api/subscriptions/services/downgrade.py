"""
Shared logic for processing scheduled subscription downgrades.
Used by the management command and Celery beat task.
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from api.subscriptions.models import CompanySubscription, SubscriptionHistory, SubscriptionPlan

logger = logging.getLogger(__name__)


@dataclass
class DowngradeProcessResult:
    total_found: int = 0
    processed_count: int = 0
    error_count: int = 0
    errors: list = field(default_factory=list)


def get_pending_downgrades(days_ahead: int = 0):
    """Return subscriptions with downgrades due on or before the cutoff date."""
    cutoff_date = timezone.now() + timedelta(days=days_ahead)
    return CompanySubscription.objects.filter(
        pending_downgrade_plan__isnull=False,
        scheduled_downgrade_date__isnull=False,
        scheduled_downgrade_date__lte=cutoff_date,
    ).select_related("company", "plan", "pending_downgrade_plan")


def apply_single_downgrade(subscription: CompanySubscription) -> None:
    """Apply a scheduled downgrade for one subscription."""
    with transaction.atomic():
        old_plan = subscription.plan
        target_plan = subscription.pending_downgrade_plan

        subscription.apply_scheduled_downgrade()
        subscription.start_date = timezone.now()

        if target_plan.plan_type == SubscriptionPlan.PlanType.FREE:
            subscription.next_payment_date = None
        elif target_plan.billing_interval == SubscriptionPlan.BillingInterval.MONTHLY:
            subscription.next_payment_date = timezone.now() + timedelta(days=30)
        elif target_plan.billing_interval == SubscriptionPlan.BillingInterval.SEMI_ANNUAL:
            subscription.next_payment_date = timezone.now() + timedelta(days=180)
        elif target_plan.billing_interval == SubscriptionPlan.BillingInterval.ANNUAL:
            subscription.next_payment_date = timezone.now() + timedelta(days=365)

        subscription.save()

        SubscriptionHistory.objects.create(
            subscription=subscription,
            change_type=SubscriptionHistory.ChangeType.DOWNGRADED,
            previous_plan=old_plan,
            new_plan=target_plan,
            reason=f"Scheduled downgrade applied: {old_plan.name} → {target_plan.name}",
        )

        logger.info(
            "Applied scheduled downgrade for company %s: %s → %s",
            subscription.company.id,
            old_plan.name,
            target_plan.name,
        )


def process_pending_downgrades(dry_run: bool = False, days_ahead: int = 0) -> DowngradeProcessResult:
    """
    Process all subscription downgrades scheduled on or before the cutoff date.

    Args:
        dry_run: If True, count matches but do not apply changes.
        days_ahead: Also include downgrades scheduled up to N days in the future.

    Returns:
        DowngradeProcessResult with counts and any per-subscription errors.
    """
    result = DowngradeProcessResult()
    pending_subscriptions = get_pending_downgrades(days_ahead=days_ahead)
    result.total_found = pending_subscriptions.count()

    for subscription in pending_subscriptions:
        try:
            if not dry_run:
                apply_single_downgrade(subscription)
            result.processed_count += 1
        except Exception as exc:
            result.error_count += 1
            error_detail = {
                "subscription_id": subscription.id,
                "company_id": subscription.company_id,
                "company_name": subscription.company.company_name,
                "error": str(exc),
            }
            result.errors.append(error_detail)
            logger.exception(
                "Error processing downgrade for subscription %s",
                subscription.id,
            )

    return result
