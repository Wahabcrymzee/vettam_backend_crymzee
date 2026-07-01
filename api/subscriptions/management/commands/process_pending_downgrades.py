"""
Management command to process pending subscription downgrades.
This command should be run periodically (e.g., daily) to check for and apply
scheduled downgrades that have reached their execution date.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from api.subscriptions.services.downgrade import get_pending_downgrades, process_pending_downgrades


class Command(BaseCommand):
    help = "Process pending subscription downgrades that have reached their scheduled date"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be done without actually making changes",
        )
        parser.add_argument(
            "--days-ahead",
            type=int,
            default=0,
            help="Process downgrades scheduled up to N days in the future (default: 0 for today only)",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        days_ahead = options["days_ahead"]
        cutoff_date = timezone.now() + timedelta(days=days_ahead)

        self.stdout.write(f"Processing pending downgrades scheduled up to: {cutoff_date}")
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN MODE - No changes will be made"))

        pending_subscriptions = get_pending_downgrades(days_ahead=days_ahead)

        for subscription in pending_subscriptions:
            self.stdout.write(
                f"Processing downgrade for {subscription.company.company_name} "
                f"(ID: {subscription.company.id})"
            )
            self.stdout.write(
                f"  Current plan: {subscription.plan.name} -> "
                f"Target plan: {subscription.pending_downgrade_plan.name}"
            )
            self.stdout.write(f"  Scheduled for: {subscription.scheduled_downgrade_date}")

            if dry_run:
                self.stdout.write(self.style.WARNING("  → Would apply downgrade (DRY RUN)"))

        result = process_pending_downgrades(dry_run=dry_run, days_ahead=days_ahead)

        if not dry_run and result.processed_count:
            self.stdout.write(self.style.SUCCESS(f"  ✓ Applied {result.processed_count} downgrade(s)"))

        self.stdout.write("\n" + "=" * 50)
        if dry_run:
            self.stdout.write("DRY RUN SUMMARY:")
        else:
            self.stdout.write("PROCESSING SUMMARY:")
        self.stdout.write(f"  Total subscriptions found: {result.total_found}")
        self.stdout.write(f"  Successfully processed: {result.processed_count}")
        if result.error_count > 0:
            self.stdout.write(self.style.ERROR(f"  Errors encountered: {result.error_count}"))
            for error in result.errors:
                self.stdout.write(
                    self.style.ERROR(
                        f"    - {error['company_name']} (subscription {error['subscription_id']}): "
                        f"{error['error']}"
                    )
                )
        else:
            self.stdout.write(self.style.SUCCESS("  No errors encountered"))
