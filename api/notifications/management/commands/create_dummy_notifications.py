from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from api.notifications.models import Notification

User = get_user_model()


class Command(BaseCommand):
    help = 'Create dummy notifications for testing'

    def add_arguments(self, parser):
        parser.add_argument(
            '--user-id',
            type=int,
            help='Create notifications for specific user ID'
        )
        parser.add_argument(
            '--count',
            type=int,
            default=20,
            help='Number of dummy notifications to create (default: 20)'
        )
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing notifications first'
        )

    def handle(self, *args, **options):
        user_id = options.get('user_id')
        count = options.get('count', 20)
        clear = options.get('clear', False)

        # Get user
        if user_id:
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'User with ID {user_id} not found'))
                return
        else:
            # Get first employer user
            user = User.objects.filter(role=User.Role.EMPLOYER).first()
            if not user:
                self.stdout.write(self.style.ERROR('No employer user found. Create one first.'))
                return

        # Clear existing notifications if requested
        if clear:
            Notification.objects.filter(user=user).delete()
            self.stdout.write(self.style.WARNING(f'Cleared existing notifications for {user.email}'))

        # Create dummy notifications
        notifications_data = [
            # Disputes
            {
                'title': 'New Dispute: Work History Discrepancy',
                'body': 'Employee John Doe raised a dispute about work history mismatch for period Jan 2024.',
                'notification_type': Notification.NotificationType.DISPUTE_RAISED,
                'is_priority': True,
                'ref_id': 1,
                'data': {'employee_id': 1, 'dispute_id': 1, 'reason': 'work_history_mismatch'}
            },
            {
                'title': 'Dispute Response Received',
                'body': 'Admin has responded to your dispute about work history.',
                'notification_type': Notification.NotificationType.DISPUTE_RESPONDED,
                'is_priority': True,
                'ref_id': 1,
                'data': {'dispute_id': 1}
            },
            {
                'title': 'Dispute Resolved',
                'body': 'Your dispute about work history has been resolved.',
                'notification_type': Notification.NotificationType.DISPUTE_RESOLVED,
                'is_priority': False,
                'ref_id': 1,
                'data': {'dispute_id': 1}
            },
            {
                'title': 'New Dispute: Salary Discrepancy',
                'body': 'Employee Jane Smith raised a dispute about salary records.',
                'notification_type': Notification.NotificationType.DISPUTE_RAISED,
                'is_priority': True,
                'ref_id': 2,
                'data': {'employee_id': 2, 'dispute_id': 2, 'reason': 'salary_discrepancy'}
            },

            # Performance Reviews - Due
            {
                'title': 'Performance Review Due Tomorrow',
                'body': 'Performance review for John Doe is due tomorrow.',
                'notification_type': Notification.NotificationType.REVIEW_DUE,
                'is_priority': True,
                'ref_id': 10,
                'data': {'employee_id': 1, 'review_id': 10, 'due_date': (timezone.now() + timedelta(days=1)).isoformat()}
            },
            {
                'title': 'Performance Review Due This Week',
                'body': 'Performance review for Jane Smith is due this week.',
                'notification_type': Notification.NotificationType.REVIEW_DUE,
                'is_priority': True,
                'ref_id': 11,
                'data': {'employee_id': 2, 'review_id': 11, 'due_date': (timezone.now() + timedelta(days=3)).isoformat()}
            },

            # Performance Reviews - Overdue
            {
                'title': 'URGENT: Performance Review OVERDUE',
                'body': 'Performance review for Mike Johnson is 5 days overdue!',
                'notification_type': Notification.NotificationType.REVIEW_OVERDUE,
                'is_priority': True,
                'ref_id': 12,
                'data': {'employee_id': 3, 'review_id': 12, 'days_overdue': 5}
            },
            {
                'title': 'URGENT: Performance Review OVERDUE',
                'body': 'Performance review for Sarah Williams is 2 days overdue.',
                'notification_type': Notification.NotificationType.REVIEW_OVERDUE,
                'is_priority': True,
                'ref_id': 13,
                'data': {'employee_id': 4, 'review_id': 13, 'days_overdue': 2}
            },

            # Performance Reviews - Pending
            {
                'title': 'Performance Review Pending Submission',
                'body': 'Your performance review for Robert Davis is pending submission.',
                'notification_type': Notification.NotificationType.REVIEW_PENDING,
                'is_priority': False,
                'ref_id': 14,
                'data': {'employee_id': 5, 'review_id': 14}
            },

            # Performance Reviews - Completed
            {
                'title': 'Performance Review Completed',
                'body': 'Performance review for Emily Brown has been completed.',
                'notification_type': Notification.NotificationType.REVIEW_COMPLETED,
                'is_priority': False,
                'ref_id': 15,
                'data': {'employee_id': 6, 'review_id': 15}
            },

            # Subscriptions - Expiring
            {
                'title': 'Your Subscription Expires in 7 Days',
                'body': 'Your Basic Monthly subscription expires in 7 days. Renew now to avoid interruption.',
                'notification_type': Notification.NotificationType.SUBSCRIPTION_EXPIRING,
                'is_priority': True,
                'ref_id': 100,
                'data': {'subscription_id': 100, 'plan_name': 'Basic Monthly', 'expiry_date': (timezone.now() + timedelta(days=7)).isoformat()}
            },
            {
                'title': 'Your Subscription Expires in 3 Days',
                'body': 'Your Professional Plan expires in 3 days. Upgrade or renew today.',
                'notification_type': Notification.NotificationType.SUBSCRIPTION_EXPIRING,
                'is_priority': True,
                'ref_id': 101,
                'data': {'subscription_id': 101, 'plan_name': 'Professional', 'expiry_date': (timezone.now() + timedelta(days=3)).isoformat()}
            },

            # Subscriptions - Expired
            {
                'title': 'Your Subscription Has Expired',
                'body': 'Your Enterprise subscription has expired. Please renew to continue using premium features.',
                'notification_type': Notification.NotificationType.SUBSCRIPTION_EXPIRED,
                'is_priority': True,
                'ref_id': 102,
                'data': {'subscription_id': 102, 'plan_name': 'Enterprise', 'action_needed': True}
            },

            # Subscriptions - Upgraded
            {
                'title': 'Subscription Upgraded Successfully',
                'body': 'Your subscription has been upgraded from Basic to Professional.',
                'notification_type': Notification.NotificationType.SUBSCRIPTION_UPGRADED,
                'is_priority': False,
                'ref_id': 103,
                'data': {'subscription_id': 103, 'old_plan': 'Basic', 'new_plan': 'Professional'}
            },

            # Subscriptions - Downgraded
            {
                'title': 'Subscription Downgraded',
                'body': 'Your subscription has been downgraded from Professional to Basic.',
                'notification_type': Notification.NotificationType.SUBSCRIPTION_DOWNGRADED,
                'is_priority': False,
                'ref_id': 104,
                'data': {'subscription_id': 104, 'old_plan': 'Professional', 'new_plan': 'Basic'}
            },

            # Employee Notifications
            {
                'title': 'New Employee Added',
                'body': 'New employee Alice Cooper has been added to your account.',
                'notification_type': Notification.NotificationType.EMPLOYEE_ADDED,
                'is_priority': False,
                'ref_id': 200,
                'data': {'employee_id': 7, 'employee_name': 'Alice Cooper'}
            },
            {
                'title': 'Employee History Updated',
                'body': 'Employee David Wilson\'s work history has been updated.',
                'notification_type': Notification.NotificationType.EMPLOYEE_HISTORY_UPDATED,
                'is_priority': False,
                'ref_id': 201,
                'data': {'employee_id': 8, 'employee_name': 'David Wilson'}
            },

            # System Notifications
            {
                'title': 'System Maintenance',
                'body': 'System maintenance scheduled for tomorrow at 2 AM UTC.',
                'notification_type': Notification.NotificationType.SYSTEM,
                'is_priority': False,
                'ref_id': 300,
                'data': {'maintenance_time': (timezone.now() + timedelta(days=1)).isoformat()}
            },
        ]

        # Create notifications (some read, some unread)
        created_count = 0
        for i, notif_data in enumerate(notifications_data):
            # Make about 30% of them read
            is_read = i % 3 == 0
            
            notification = Notification.objects.create(
                user=user,
                title=notif_data['title'],
                body=notif_data['body'],
                notification_type=notif_data['notification_type'],
                is_priority=notif_data['is_priority'],
                is_read=is_read,
                ref_id=notif_data['ref_id'],
                data=notif_data['data'],
                created_at=timezone.now() - timedelta(hours=created_count)  # Spread across time
            )
            created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Successfully created {created_count} dummy notifications for user {user.email}'
            )
        )
