import logging

from celery import shared_task

from api.employees.services.account_lifecycle import expire_stale_rejoin_requests

logger = logging.getLogger(__name__)


@shared_task
def expire_rejoin_requests_task():
    """Mark pending rejoin requests past their expiry date as expired."""
    expired = expire_stale_rejoin_requests()
    logger.info("Expired %s stale rejoin request(s)", expired)
    return expired
