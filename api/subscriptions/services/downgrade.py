"""
Shared logic for processing scheduled subscription downgrades.
Used by the management command and Celery beat task.
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from api.subscriptions.models import CompanySubscription, SubscriptionHistory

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
    """
    Apply a scheduled downgrade for one subscription.

    Re-validates the guards that were checked at schedule time, because a lot can
    change during the days/months between "downgrade scheduled" and "downgrade due":
    - The company may have hired more employees than the target plan allows.
    - The target plan may have since been deactivated.
    In either case we raise so the caller records it as an actionable error instead
    of silently degrading the company's service or downgrading to a dead plan. The
    pending downgrade is left untouched so it's retried on the next run once fixed.
    """
    with transaction.atomic():
        # Re-fetch with a row lock in case an upgrade/downgrade request for this
        # same subscription is being processed concurrently via the API.
        subscription = CompanySubscription.objects.select_for_update().select_related(
            "company", "plan"
        ).get(id=subscription.id)

        old_plan = subscription.plan
        target_plan = subscription.pending_downgrade_plan

        if not target_plan:
            # Downgrade was already applied/cancelled by another process; nothing to do.
            logger.info(
                "Skipping downgrade for subscription %s: no pending downgrade plan (already processed).",
                subscription.id,
            )
            return

        if not target_plan.is_active:
            raise ValueError(
                f"Cannot apply downgrade for company {subscription.company_id}: "
                f"target plan '{target_plan.name}' is no longer active. Manual intervention required."
            )

        if target_plan.max_employees and subscription.current_employee_count > target_plan.max_employees:
            employees_to_remove = subscription.current_employee_count - target_plan.max_employees
            raise ValueError(
                f"Cannot apply downgrade for company {subscription.company_id}: "
                f"has {subscription.current_employee_count} employees but '{target_plan.name}' "
                f"allows only {target_plan.max_employees}. Remove {employees_to_remove} employee(s) first."
            )

        subscription.apply_scheduled_downgrade()
        subscription.start_date = timezone.now()
        # Single source of truth for billing-cycle length (see SubscriptionPlan.compute_next_payment_date).
        subscription.next_payment_date = target_plan.compute_next_payment_date()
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
