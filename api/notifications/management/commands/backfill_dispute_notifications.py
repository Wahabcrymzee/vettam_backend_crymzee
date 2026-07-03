from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from api.disputes.models import Dispute
from api.notifications.models import Notification
from api.notifications.services import notify_user

User = get_user_model()


class Command(BaseCommand):
    help = "Create missing dispute_raised notifications for disputes that have none."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be created without writing to the database",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        created_count = 0

        disputes = Dispute.objects.select_related(
            "company__owner_user",
            "employee",
            "review__employment_record",
        ).order_by("id")

        for dispute in disputes:
            employer_user = dispute.company.owner_user
            exists = Notification.objects.filter(
                user=employer_user,
                notification_type=Notification.NotificationType.DISPUTE_RAISED,
                ref_id=dispute.id,
            ).exists()

            if exists:
                continue

            employee_name = dispute.employee.full_name
            reason_preview = dispute.reason[:100]
            if len(dispute.reason) > 100:
                reason_preview += "..."

            self.stdout.write(
                f"Dispute #{dispute.id}: create notification for employer {employer_user.email}"
            )

            if dry_run:
                created_count += 1
                continue

            notification = notify_user(
                user=employer_user,
                title=f"New Dispute: {dispute.title}",
                body=f"Employee {employee_name} raised a dispute: {reason_preview}",
                notification_type=Notification.NotificationType.DISPUTE_RAISED,
                is_priority=True,
                ref_id=dispute.id,
                send_push=False,
                data={
                    "employee_id": dispute.employee_id,
                    "employee_name": employee_name,
                    "dispute_id": dispute.id,
                    "title": dispute.title,
                    "review_id": dispute.review_id,
                    "record_id": (
                        dispute.review.employment_record_id if dispute.review_id else None
                    ),
                },
            )
            if notification:
                created_count += 1

        if dry_run:
            self.stdout.write(self.style.WARNING(f"Dry run: {created_count} notification(s) would be created."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Created {created_count} notification(s)."))
