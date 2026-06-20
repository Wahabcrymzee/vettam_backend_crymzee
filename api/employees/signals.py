from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from django.utils import timezone

from api.employees.models import EmployeeProfile
from api.notifications.models import Notification


@receiver(post_save, sender=EmployeeProfile)
def notify_employee_added(sender, instance, created, **kwargs):
    """Create EMPLOYEE_ADDED notification when new employee is added"""
    if created:
        try:
            # Get employer/company owner
            company = instance.company
            employer_user = company.owner_user
            
            Notification.objects.create(
                user=employer_user,
                title="New Employee Added",
                body=f"New employee {instance.full_name} has been added to your company.",
                notification_type=Notification.NotificationType.EMPLOYEE_ADDED,
                is_priority=False,
                ref_id=instance.id,
                data={
                    'employee_id': instance.id,
                    'employee_name': instance.full_name,
                    'employee_email': instance.user.email,
                    'added_date': timezone.now().isoformat()
                }
            )
        except Exception as e:
            # Silently handle if company or owner not found
            pass


@receiver(pre_delete, sender=EmployeeProfile)
def notify_employee_removed(sender, instance, **kwargs):
    """Create EMPLOYEE_REMOVED notification before employee is deleted"""
    try:
        # Get employer/company owner
        company = instance.company
        employer_user = company.owner_user
        
        Notification.objects.create(
            user=employer_user,
            title="Employee Removed",
            body=f"Employee {instance.full_name} has been removed from your company.",
            notification_type=Notification.NotificationType.EMPLOYEE_REMOVED,
            is_priority=False,
            ref_id=instance.id,
            data={
                'employee_id': instance.id,
                'employee_name': instance.full_name,
                'removed_date': timezone.now().isoformat()
            }
        )
    except Exception as e:
        # Silently handle if company or owner not found
        pass


# Import signals in apps.py ready() method to ensure they are registered
