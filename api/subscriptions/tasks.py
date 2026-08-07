from celery import shared_task

from api.subscriptions.services.downgrade import process_pending_downgrades
from api.subscriptions.services.trial_billing import process_trial_and_authorization_renewals


@shared_task
def process_pending_downgrades_task(dry_run: bool = False, days_ahead: int = 0):
    """
    Daily Celery task. Apply scheduled subscription downgrades whose date has passed.
    """
    result = process_pending_downgrades(dry_run=dry_run, days_ahead=days_ahead)
    return {
        "total_found": result.total_found,
        "processed_count": result.processed_count,
        "error_count": result.error_count,
        "errors": result.errors,
    }


@shared_task
def check_trial_subscriptions_task():
    """
    Daily Celery task. Process expired trials and recurring renewals for
    subscriptions that use reusable authorization codes.
    """
    result = process_trial_and_authorization_renewals()
    return {
        "trial_due_found": result.trial_due_found,
        "trial_charged_successfully": result.trial_charged_successfully,
        "trial_charge_failed": result.trial_charge_failed,
        "renewal_due_found": result.renewal_due_found,
        "renewals_charged_successfully": result.renewals_charged_successfully,
        "renewals_charge_failed": result.renewals_charge_failed,
        "reminders_sent": result.reminders_sent,
        "errors": result.errors,
    }
