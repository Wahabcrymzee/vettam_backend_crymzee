from celery import shared_task

from api.subscriptions.services.downgrade import process_pending_downgrades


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
