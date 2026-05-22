from celery import shared_task
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta
from django.conf import settings

from api.notifications.services import send_and_save_notification
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview


@shared_task
def send_review_due_reminders():
    """
    Runs daily. Finds all active employment records where the performance review
    is overdue or due soon (within REVIEW_DUE_SOON_DAYS), and no review has been
    submitted in the current review period. Notifies the employer (company owner).
    """
    today = date.today()
    review_due_soon_days = getattr(settings, "REVIEW_DUE_SOON_DAYS", 7)

    active_records = EmploymentRecord.objects.filter(
        status=EmploymentRecord.Status.ACTIVE,
        review_due_date__isnull=False,
        review_due_date__lte=today + timedelta(days=review_due_soon_days),
    ).select_related("employee", "company", "company__owner_user")

    reminder_count = 0

    for record in active_records:
        days_remaining = (record.review_due_date - today).days

        # Skip if already reviewed in the current period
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

        if days_remaining < 0:
            overdue_days = abs(days_remaining)
            title = "Performance Review Overdue"
            message = (
                f"{employee_name}'s performance review is overdue by "
                f"{overdue_days} day{'s' if overdue_days != 1 else ''}. "
                "Please submit it as soon as possible."
            )
        else:
            title = "Performance Review Due Soon"
            message = (
                f"{employee_name}'s performance review is due in "
                f"{days_remaining} day{'s' if days_remaining != 1 else ''}."
            )

        details = {
            "type": "review_due_reminder",
            "employment_record_id": record.id,
            "employee_name": employee_name,
            "days_remaining": days_remaining,
        }

        send_and_save_notification(
            user=employer_user,
            title=title,
            message=message,
            ref_id=record.id,
            details=details,
        )
        reminder_count += 1

    return f"Review due reminders sent: {reminder_count}"


@shared_task
def notify_employee_new_review(review_id: int):
    """
    Called inline (via .delay()) after a new PerformanceReview is created.
    Notifies the employee that a review has been submitted for them.
    """
    try:
        review = PerformanceReview.objects.select_related(
            "employee__user", "company"
        ).get(id=review_id)
    except PerformanceReview.DoesNotExist:
        return f"Review {review_id} not found"

    employee_user = review.employee.user
    company_name = review.company.company_name

    title = "New Performance Review"
    message = f"You have received a new performance review from {company_name}."
    details = {
        "type": "new_review",
        "review_id": review.id,
        "company": company_name,
        "rating": review.rating,
    }

    send_and_save_notification(
        user=employee_user,
        title=title,
        message=message,
        ref_id=review.id,
        details=details,
    )
    return f"Notified employee for review {review_id}"


@shared_task
def notify_dispute_status_changed(dispute_id: int):
    """
    Called inline (via .delay()) when a dispute status is updated.
    Notifies the employee about the new status.
    """
    from api.disputes.models import Dispute

    try:
        dispute = Dispute.objects.select_related("employee__user", "company").get(id=dispute_id)
    except Dispute.DoesNotExist:
        return f"Dispute {dispute_id} not found"

    employee_user = dispute.employee.user
    status_display = dispute.status.capitalize()

    title = "Dispute Status Updated"
    message = f"Your dispute has been updated to: {status_display}."
    if dispute.final_decision:
        message += f" Decision: {dispute.final_decision}"

    details = {
        "type": "dispute_status_update",
        "dispute_id": dispute.id,
        "status": dispute.status,
    }

    send_and_save_notification(
        user=employee_user,
        title=title,
        message=message,
        ref_id=dispute.id,
        details=details,
    )
    return f"Notified employee for dispute {dispute_id}"

