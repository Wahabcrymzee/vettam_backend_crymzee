from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings
from django.utils import timezone
import logging

from api.subscriptions.models import CompanySubscription, SubscriptionPlan

logger = logging.getLogger('api.subscriptions')

User = settings.AUTH_USER_MODEL


@receiver(post_save, sender='companies.Company')
def allocate_free_subscription_on_company_creation(sender, instance, created, **kwargs):
    """
    Automatically allocate Free subscription when a new company is created.
    This runs when an employer registers.
    """
    if created:
        try:
            # Get the Free plan
            free_plan = SubscriptionPlan.objects.get(plan_type=SubscriptionPlan.PlanType.FREE)
            
            # Create Free subscription for the company
            subscription = CompanySubscription.objects.create(
                company=instance,
                plan=free_plan,
                status=CompanySubscription.SubscriptionStatus.ACTIVE,
                start_date=timezone.now()
            )
            
            logger.info(f"[SIGNAL] Free subscription allocated to company: {instance.company_name} (ID: {instance.id})")
            logger.info(f"[SIGNAL] Subscription created: {subscription.id} with plan: {free_plan.name}")
            
        except SubscriptionPlan.DoesNotExist:
            logger.error(f"[SIGNAL] Free plan not found when creating subscription for company: {instance.company_name}")
        except CompanySubscription.DoesNotExist:
            pass  # Subscription already exists
        except Exception as e:
            logger.error(f"[SIGNAL] Error allocating free subscription to company {instance.company_name}: {str(e)}", exc_info=True)
