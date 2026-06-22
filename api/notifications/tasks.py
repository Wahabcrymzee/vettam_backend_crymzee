from celery import shared_task
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.utils import timezone

from api.notifications.models import Notification
from api.notifications.services import notify_user
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview


@shared_task
def check_reviews_due():
    """
    Daily task. Check for performance reviews due in the next 7 days.
    Create REVIEW_DUE notifications for employers.
    """
    now = timezone.now()
    due_soon = now + timedelta(days=7)
    review_due_soon_days = getattr(settings, "REVIEW_DUE_SOON_DAYS", 7)

    active_records = EmploymentRecord.objects.filter(
        status=EmploymentRecord.Status.ACTIVE,
        review_due_date__isnull=False,
        review_due_date__lte=now.date() + timedelta(days=review_due_soon_days),
        review_due_date__gte=now.date(),
    ).select_related("employee", "company", "company__owner_user")

    for record in active_records:
        days_remaining = (record.review_due_date - now.date()).days

        # Skip if already reviewed in current period
        period_start = record.review_due_date - relativedelta(
            months=getattr(settings, "REVIEW_DUE_MONTHS", 6)
        )
        already_reviewed = PerformanceReview.objects.filter(
            employment_record=record,
            created_at__date__gte=period_start,
        ).exists()

        if already_reviewed:
            continue

        employer_user = record.company.owner_user
        employee_name = record.employee.full_name

        # Check if notification already exists
        if not Notification.objects.filter(
            user=employer_user,
            notification_type=Notification.NotificationType.REVIEW_DUE,
            ref_id=record.id,
            is_read=False
        ).exists():

            notify_user(
                user=employer_user,
                title=f"Performance Review Due in {days_remaining} Days",
                body=f"Performance review for {employee_name} is due on {record.review_due_date}",
                notification_type=Notification.NotificationType.REVIEW_DUE,
                is_priority=True,
                ref_id=record.id,
                data={
                    "employee_id": record.employee.id,
                    "employee_name": employee_name,
                    "record_id": record.id,
                    "due_date": record.review_due_date.isoformat(),
                    "days_left": days_remaining,
                },
            )

    return f"Review due checks completed"


@shared_task
def check_reviews_overdue():
    """
    Task runs every 2 hours. Check for overdue performance reviews.
    Create REVIEW_OVERDUE notifications for employers.
    """
    now = timezone.now()

    # Get overdue reviews
    overdue_records = EmploymentRecord.objects.filter(
        status=EmploymentRecord.Status.ACTIVE,
        review_due_date__isnull=False,
        review_due_date__lt=now.date(),
    ).select_related("employee", "company", "company__owner_user")

    for record in overdue_records:
        # Skip if review already submitted
        period_start = record.review_due_date - relativedelta(
            months=getattr(settings, "REVIEW_DUE_MONTHS", 6)
        )
        already_reviewed = PerformanceReview.objects.filter(
            employment_record=record,
            created_at__date__gte=period_start,
        ).exists()

        if already_reviewed:
            continue

        employer_user = record.company.owner_user
        employee_name = record.employee.full_name
        days_overdue = (now.date() - record.review_due_date).days

        # Create overdue notification if not already exists
        if not Notification.objects.filter(
            user=employer_user,
            notification_type=Notification.NotificationType.REVIEW_OVERDUE,
            ref_id=record.id,
            is_read=False
        ).exists():

            notify_user(
                user=employer_user,
                title="URGENT: Performance Review OVERDUE",
                body=f"Performance review for {employee_name} is {days_overdue} days overdue!",
                notification_type=Notification.NotificationType.REVIEW_OVERDUE,
                is_priority=True,
                ref_id=record.id,
                data={
                    "employee_id": record.employee.id,
                    "employee_name": employee_name,
                    "record_id": record.id,
                    "due_date": record.review_due_date.isoformat(),
                    "days_overdue": days_overdue,
                },
            )

    return f"Overdue review checks completed"


@shared_task
def check_subscriptions_expiring():
    """
    Daily task. Check for subscriptions expiring in 7 days.
    Create SUBSCRIPTION_EXPIRING notifications.
    """
    from api.subscriptions.models import CompanySubscription

    now = timezone.now()
    expiring_soon = now + timedelta(days=7)

    subscriptions = CompanySubscription.objects.filter(
        next_payment_date__lte=expiring_soon,
        next_payment_date__gte=now,
        status='active'
    ).select_related('company', 'company__owner_user', 'plan')

    for sub in subscriptions:
        employer_user = sub.company.owner_user
        days_left = (sub.next_payment_date - now).days

        # Check if notification already exists
        if not Notification.objects.filter(
            user=employer_user,
            notification_type=Notification.NotificationType.SUBSCRIPTION_EXPIRING,
            ref_id=sub.id,
            is_read=False
        ).exists():

            notify_user(
                user=employer_user,
                title=f"Your Subscription Expires in {days_left} Days",
                body=(
                    f"Your {sub.plan.name} subscription expires on "
                    f"{sub.next_payment_date.date()}. Renew now to avoid interruption."
                ),
                notification_type=Notification.NotificationType.SUBSCRIPTION_EXPIRING,
                is_priority=True,
                ref_id=sub.id,
                data={
                    "subscription_id": sub.id,
                    "plan_name": sub.plan.name,
                    "plan_type": sub.plan.plan_type,
                    "expiry_date": sub.next_payment_date.isoformat(),
                    "days_left": days_left,
                },
            )

    return f"Subscription expiry checks completed"
