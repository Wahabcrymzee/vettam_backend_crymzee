"""
Views for subscription management in VettamHR.
Handles subscription plans, payments, and subscription lifecycle for both admin and employers.
"""

import json
import uuid
import logging
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Count, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from rest_framework import status, permissions, filters, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin, CreateModelMixin, UpdateModelMixin, DestroyModelMixin
from rest_framework.permissions import AllowAny

from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployer, IsAdmin
from api.core.utils import DotsValidationError
from api.subscriptions.models import (
    SubscriptionPlan,
    CompanySubscription,
    PaymentTransaction,
    SubscriptionHistory
)
from api.subscriptions.serializers import (
    SubscriptionPlanSerializer,
    AdminSubscriptionPlanSerializer,
    CompanySubscriptionSerializer,
    PaymentTransactionSerializer,
    InitializePaymentSerializer,
    VerifyPaymentSerializer,
    SubscriptionUpgradeSerializer,
    CancelSubscriptionSerializer,
    SubscriptionHistorySerializer,
    SubscriptionPlanComparison,
    EmployerRegistrationPlanSerializer,
    CompanySubscriptionStatsSerializer,
    PaymentWebhookSerializer
)
from api.subscriptions.paystack import PaystackService

logger = logging.getLogger(__name__)


class SubscriptionPlanViewSet(ListModelMixin, RetrieveModelMixin, CreateModelMixin, UpdateModelMixin, DestroyModelMixin, GenericDotsViewSet):
    """
    ViewSet for subscription plans.
    Provides different functionality based on user type.
    """
    serializer_class = SubscriptionPlanSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'plan_type', 'description']
    ordering_fields = ['plan_type', 'billing_interval', 'price']
    ordering = ['plan_type', 'billing_interval']

    def get_queryset(self):
        """Get all active subscription plans"""
        return SubscriptionPlan.objects.filter(is_active=True).order_by('plan_type', 'billing_interval')

    def get_serializer_class(self):
        """Use different serializers based on action and permissions"""
        if self.action in ['create', 'update', 'partial_update'] and self.request.user.is_staff:
            return AdminSubscriptionPlanSerializer
        return SubscriptionPlanSerializer

    def get_permissions(self):
        """Set permissions based on action"""
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            self.permission_classes = [permissions.IsAdminUser]
        elif self.action in ['list', 'retrieve']:
            # Allow anyone (including unauthenticated) to view plans
            self.permission_classes = [AllowAny]
        else:
            self.permission_classes = [permissions.IsAuthenticated]
        return super().get_permissions()

    def update(self, request, *args, **kwargs):
        """Update subscription plan (admin only)"""
        plan = self.get_object()
        serializer = self.get_serializer(plan, data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        
        logger.info(f"Admin {request.user.email} updated subscription plan: {plan.name}")
        
        return Response({
            'message': f'Plan "{plan.name}" updated successfully',
            'data': serializer.data
        }, status=status.HTTP_200_OK)

    def partial_update(self, request, *args, **kwargs):
        """Partially update subscription plan (admin only)"""
        plan = self.get_object()
        serializer = self.get_serializer(plan, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        
        logger.info(f"Admin {request.user.email} partially updated subscription plan: {plan.name}")
        
        return Response({
            'message': f'Plan "{plan.name}" updated successfully',
            'data': serializer.data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'])
    def by_plan_type(self, request):
        """
        Get plans grouped by plan type.
        Used during employer registration.
        """
        plans_by_type = {}
        plans = self.get_queryset()
        
        for plan in plans:
            plan_type = plan.plan_type
            if plan_type not in plans_by_type:
                plans_by_type[plan_type] = {
                    'plan_type': plan_type,
                    'plans': []
                }
            plans_by_type[plan_type]['plans'].append(plan)
        
        # Serialize grouped plans
        serialized_data = []
        for plan_type_data in plans_by_type.values():
            serializer = EmployerRegistrationPlanSerializer(plan_type_data)
            serialized_data.append(serializer.data)
        
        return Response(serialized_data)

    @action(detail=False, methods=['get'], permission_classes=[IsEmployer])
    def comparison(self, request):
        """
        Compare current plan with available upgrade/downgrade options.
        """
        company = request.user.company
        
        try:
            current_subscription = company.subscription
            current_plan = current_subscription.plan
        except (AttributeError, CompanySubscription.DoesNotExist):
            current_plan = None
        
        available_plans = self.get_queryset().exclude(
            id=current_plan.id if current_plan else None
        )
        
        # Categorize plans as upgrades or downgrades based on price
        upgrade_options = []
        downgrade_options = []
        
        if current_plan:
            for plan in available_plans:
                if plan.price > current_plan.price:
                    upgrade_options.append(plan)
                elif plan.price < current_plan.price:
                    downgrade_options.append(plan)
        
        comparison_data = {
            'current_plan': current_plan,
            'available_plans': available_plans,
            'upgrade_options': upgrade_options,
            'downgrade_options': downgrade_options
        }
        
        serializer = SubscriptionPlanComparison(comparison_data)
        return Response(serializer.data)


class CompanySubscriptionViewSet(ListModelMixin, RetrieveModelMixin, GenericDotsViewSet):
    """
    ViewSet for managing company subscriptions.
    """
    serializer_class = CompanySubscriptionSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['company__name', 'plan__name', 'status']
    ordering_fields = ['created_at', 'start_date', 'next_payment_date']
    ordering = ['-created_at']

    def get_queryset(self):
        """Filter subscriptions based on user role"""
        if self.request.user.is_staff:
            # Admin can see all subscriptions
            return CompanySubscription.objects.select_related('company', 'plan').all()
        elif hasattr(self.request.user, 'company'):
            # Employers can only see their company's subscription
            return CompanySubscription.objects.filter(
                company=self.request.user.company
            ).select_related('company', 'plan')
        else:
            return CompanySubscription.objects.none()

    @action(detail=False, methods=['get'], permission_classes=[IsEmployer])
    def current(self, request):
        """
        Get current subscription for the authenticated employer's company.
        """
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'status': 'inactive',
                    'message': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'status': 'error',
                'message': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            subscription = company.subscription
            serializer = self.get_serializer(subscription)
            return Response(serializer.data)
        except CompanySubscription.DoesNotExist:
            return Response({
                'status': 'inactive',
                'message': 'No active subscription found'
            })

    @action(detail=False, methods=['post'], permission_classes=[IsEmployer])
    def upgrade(self, request, pk=None):
        """
        Upgrade/downgrade subscription to a new plan.
        """
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'error': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'error': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            subscription = company.subscription
        except CompanySubscription.DoesNotExist:
            return Response({
                'error': 'No active subscription found. Please subscribe first.'
            }, status=status.HTTP_404_NOT_FOUND)
        
        serializer = SubscriptionUpgradeSerializer(
            data=request.data,
            context={'request': request}
        )
        
        if not serializer.is_valid():
            raise DotsValidationError(serializer.errors)
        
        new_plan = get_object_or_404(
            SubscriptionPlan,
            id=serializer.validated_data['new_plan_id'],
            is_active=True
        )
        
        # Determine if this is an upgrade or downgrade
        current_plan = subscription.plan

        # Enforce employee-limit rule when moving to a smaller plan.
        # The company must first reduce its employee count to fit the target plan.
        if new_plan.max_employees < subscription.current_employee_count:
            employees_to_remove = subscription.current_employee_count - new_plan.max_employees
            return Response({
                'error': 'employee_limit_exceeded',
                'message': (
                    f'You currently have {subscription.current_employee_count} employees, but the '
                    f'{new_plan.name} plan allows a maximum of {new_plan.max_employees}. '
                    f'To downgrade to {new_plan.name}, please remove at least {employees_to_remove} '
                    f'employee(s) so your team fits within the new plan limit, then try again.'
                ),
                'current_employee_count': subscription.current_employee_count,
                'target_plan': new_plan.name,
                'target_plan_max_employees': new_plan.max_employees,
                'employees_to_remove': employees_to_remove
            }, status=status.HTTP_400_BAD_REQUEST)

        is_upgrade = new_plan.price > current_plan.price
        is_downgrade = new_plan.price <= current_plan.price
        
        if is_upgrade:
            # Handle upgrade: immediate payment required
            paystack_service = PaystackService()
            reference = f"UPGRADE-{subscription.company.id}-{uuid.uuid4().hex[:12].upper()}"
            
            # Create transaction record
            with transaction.atomic():
                payment_transaction = PaymentTransaction.objects.create(
                    reference=reference,
                    company=subscription.company,
                    subscription=subscription,
                    plan=new_plan,
                    amount=new_plan.price,
                    transaction_type=PaymentTransaction.TransactionType.UPGRADE,
                    initiated_by=request.user
                )
            
            # Initialize payment with Paystack (one-time payment)
            payment_response = paystack_service.initialize_subscription_payment(
                company=subscription.company,
                plan=new_plan,
                user_email=request.user.email,
                reference=reference,
                callback_url=serializer.validated_data.get('callback_url'),
                use_plan=False  # Use one-time payment instead of Paystack plans
            )
            
            if not payment_response.get('status'):
                payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
                payment_transaction.save()
                return Response({
                    'error': 'Payment initialization failed. Please try again.'
                }, status=status.HTTP_502_BAD_GATEWAY)
            
            return Response({
                'access_code': payment_response['data']['access_code'],
                'authorization_url': payment_response['data']['authorization_url'],
                'reference': reference,
                'message': f'Payment initialized for {new_plan.name}'
            })
            
        elif is_downgrade:
            # Handle downgrade: schedule for end of billing period
            
            # Calculate downgrade date (end of current billing period)
            if subscription.next_payment_date:
                scheduled_date = subscription.next_payment_date
            else:
                # If no next payment date, calculate based on current plan's billing interval
                from datetime import timedelta
                if current_plan.billing_interval == SubscriptionPlan.BillingInterval.MONTHLY:
                    scheduled_date = timezone.now() + timedelta(days=30)
                elif current_plan.billing_interval == SubscriptionPlan.BillingInterval.SEMI_ANNUAL:
                    scheduled_date = timezone.now() + timedelta(days=180)
                elif current_plan.billing_interval == SubscriptionPlan.BillingInterval.ANNUAL:
                    scheduled_date = timezone.now() + timedelta(days=365)
                else:
                    scheduled_date = timezone.now() + timedelta(days=30)  # default to monthly
            
            # Cancel any existing scheduled downgrade
            if subscription.has_pending_downgrade():
                subscription.cancel_scheduled_downgrade()
            
            # Schedule the new downgrade
            with transaction.atomic():
                subscription.schedule_downgrade(new_plan, scheduled_date)
                
                # Create transaction record for scheduled downgrade
                reference = f"SCHEDULED-DOWNGRADE-{subscription.company.id}-{uuid.uuid4().hex[:12].upper()}"
                PaymentTransaction.objects.create(
                    reference=reference,
                    company=subscription.company,
                    subscription=subscription,
                    plan=new_plan,
                    amount=new_plan.price,
                    transaction_type=PaymentTransaction.TransactionType.SCHEDULED_DOWNGRADE,
                    status=PaymentTransaction.TransactionStatus.SUCCESS,  # No payment needed
                    initiated_by=request.user
                )
                
                # Record history
                from api.subscriptions.models import SubscriptionHistory
                SubscriptionHistory.objects.create(
                    subscription=subscription,
                    change_type=SubscriptionHistory.ChangeType.DOWNGRADED,
                    previous_plan=current_plan,
                    new_plan=new_plan,
                    changed_by=request.user,
                    reason=f'Downgrade to {new_plan.name} scheduled for {scheduled_date.strftime("%B %d, %Y")}'
                )
            
            return Response({
                'message': f'Downgrade to {new_plan.name} has been scheduled for {scheduled_date.strftime("%B %d, %Y")}. '
                          f'Your current plan ({current_plan.name}) will remain active until then.',
                'scheduled_date': scheduled_date.isoformat(),
                'current_plan': current_plan.name,
                'target_plan': new_plan.name
            })

    @action(detail=False, methods=['post'], permission_classes=[IsEmployer])
    def cancel(self, request, pk=None):
        """
        Cancel subscription.
        """
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'error': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'error': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            subscription = company.subscription
        except CompanySubscription.DoesNotExist:
            return Response({
                'error': 'No active subscription found'
            }, status=status.HTTP_404_NOT_FOUND)
        
        serializer = CancelSubscriptionSerializer(data=request.data)
        
        if not serializer.is_valid():
            raise DotsValidationError(serializer.errors)
        
        if subscription.status != CompanySubscription.SubscriptionStatus.ACTIVE:
            return Response({
                'error': 'Only active subscriptions can be cancelled'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Cancel with Paystack if subscription code exists
        if subscription.paystack_subscription_code and subscription.email_token:
            paystack_service = PaystackService()
            cancel_response = paystack_service.api.cancel_subscription(
                subscription.paystack_subscription_code,
                subscription.email_token
            )
            
            if not cancel_response.get('status'):
                return Response({
                    'error': 'Failed to cancel subscription with payment provider. Please contact support.'
                }, status=status.HTTP_502_BAD_GATEWAY)
        
        # Update subscription status
        with transaction.atomic():
            subscription.status = CompanySubscription.SubscriptionStatus.CANCELLED
            subscription.save()
            
            # Record history
            SubscriptionHistory.objects.create(
                subscription=subscription,
                change_type=SubscriptionHistory.ChangeType.CANCELLED,
                previous_plan=subscription.plan,
                changed_by=request.user,
                reason=serializer.validated_data.get('reason', 'User cancelled subscription')
            )
        
        return Response({'message': 'Subscription cancelled successfully'})

    @action(detail=False, methods=['post'], permission_classes=[IsEmployer])
    def cancel_downgrade(self, request):
        """
        Cancel a pending downgrade.
        """
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'error': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'error': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            subscription = company.subscription
        except CompanySubscription.DoesNotExist:
            return Response({
                'error': 'No active subscription found'
            }, status=status.HTTP_404_NOT_FOUND)
        
        if not subscription.has_pending_downgrade():
            return Response({
                'error': 'No pending downgrade to cancel'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Cancel the scheduled downgrade
        target_plan = subscription.pending_downgrade_plan
        with transaction.atomic():
            subscription.cancel_scheduled_downgrade()
            
            # Record history
            SubscriptionHistory.objects.create(
                subscription=subscription,
                change_type=SubscriptionHistory.ChangeType.REACTIVATED,
                previous_plan=subscription.plan,
                new_plan=subscription.plan,
                changed_by=request.user,
                reason=f'Cancelled scheduled downgrade to {target_plan.name}'
            )
        
        return Response({
            'message': f'Scheduled downgrade to {target_plan.name} has been cancelled successfully. '
                      f'Your current plan ({subscription.plan.name}) will continue as normal.'
        })


class PaymentViewSet(ListModelMixin, RetrieveModelMixin, GenericDotsViewSet):
    """
    ViewSet for handling payment operations.
    """
    queryset = PaymentTransaction.objects.all()
    serializer_class = PaymentTransactionSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['reference', 'company__name', 'plan__name']
    ordering_fields = ['created_at', 'amount', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        """Filter transactions based on user role"""
        if self.request.user.is_staff:
            return PaymentTransaction.objects.select_related('company', 'plan').all()
        elif hasattr(self.request.user, 'company'):
            return PaymentTransaction.objects.filter(
                company=self.request.user.company
            ).select_related('company', 'plan')
        else:
            return PaymentTransaction.objects.none()

    @action(detail=False, methods=['post'], permission_classes=[IsEmployer])
    def initialize(self, request):
        """
        Initialize payment for a subscription plan.
        """
        serializer = InitializePaymentSerializer(data=request.data)
        if not serializer.is_valid():
            raise DotsValidationError(serializer.errors)
        
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'error': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'error': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        plan = get_object_or_404(
            SubscriptionPlan,
            id=serializer.validated_data['plan_id'],
            is_active=True
        )
        
        # Check if company already has an active subscription
        try:
            existing_subscription = company.subscription
            if existing_subscription.is_active():
                return Response({
                    'error': 'Company already has an active subscription. Use upgrade/downgrade instead.'
                }, status=status.HTTP_400_BAD_REQUEST)
        except CompanySubscription.DoesNotExist:
            pass
        
        # Generate unique reference
        reference = f"SUB-{company.id}-{uuid.uuid4().hex[:12].upper()}"
        
        # Create transaction record
        with transaction.atomic():
            payment_transaction = PaymentTransaction.objects.create(
                reference=reference,
                company=company,
                plan=plan,
                amount=plan.price,
                transaction_type=PaymentTransaction.TransactionType.NEW_SUBSCRIPTION,
                initiated_by=request.user
            )
        
        # Initialize payment with Paystack (one-time payment, not recurring)
        paystack_service = PaystackService()
        payment_response = paystack_service.initialize_subscription_payment(
            company=company,
            plan=plan,
            user_email=request.user.email,
            reference=reference,
            callback_url=serializer.validated_data.get('callback_url'),
            use_plan=False  # Use one-time payment instead of Paystack plans
        )
        
        if not payment_response.get('status'):
            payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
            payment_transaction.save()
            return Response({
                'error': 'Payment initialization failed. Please try again.'
            }, status=status.HTTP_502_BAD_GATEWAY)
        
        return Response({
            'access_code': payment_response['data']['access_code'],
            'authorization_url': payment_response['data']['authorization_url'],
            'reference': reference
        })

    @action(detail=False, methods=['post'], permission_classes=[IsEmployer])
    def verify(self, request):
        """
        Verify payment after completion.
        """
        serializer = VerifyPaymentSerializer(data=request.data)
        if not serializer.is_valid():
            raise DotsValidationError(serializer.errors)
        
        reference = serializer.validated_data['reference']
        
        # Get company from the owner_user relationship
        try:
            company = request.user.companies.first()
            if not company:
                return Response({
                    'error': 'No company found for this user'
                }, status=status.HTTP_404_NOT_FOUND)
        except AttributeError:
            return Response({
                'error': 'User is not an employer'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            payment_transaction = PaymentTransaction.objects.get(
                reference=reference,
                company=company
            )
        except PaymentTransaction.DoesNotExist:
            return Response({
                'error': 'Transaction not found'
            }, status=status.HTTP_404_NOT_FOUND)
        
        # Verify with Paystack
        paystack_service = PaystackService()
        verify_response = paystack_service.api.verify_transaction(reference)
        
        if not verify_response.get('status') or verify_response['data']['status'] != 'success':
            payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
            payment_transaction.paystack_response = verify_response
            payment_transaction.save()
            return Response({
                'error': 'Payment verification failed',
                'status': 'failed'
            }, status=status.HTTP_402_PAYMENT_REQUIRED)
        
        # Payment successful - activate subscription
        with transaction.atomic():
            payment_transaction.status = PaymentTransaction.TransactionStatus.SUCCESS
            payment_transaction.paystack_response = verify_response['data']
            payment_transaction.save()
            
            # Get or create company subscription
            subscription, created = CompanySubscription.objects.get_or_create(
                company=payment_transaction.company,
                defaults={
                    'plan': payment_transaction.plan,
                    'status': CompanySubscription.SubscriptionStatus.ACTIVE,
                    'start_date': timezone.now(),
                }
            )
            
            if not created:
                # Update existing subscription
                old_plan = subscription.plan
                subscription.plan = payment_transaction.plan
                subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
                subscription.start_date = timezone.now()
                
                # Cancel any pending downgrade since user has upgraded/changed plan
                if subscription.has_pending_downgrade():
                    subscription.cancel_scheduled_downgrade()
                
                # Record history
                change_type = SubscriptionHistory.ChangeType.UPGRADED if payment_transaction.transaction_type == PaymentTransaction.TransactionType.UPGRADE else SubscriptionHistory.ChangeType.CREATED
                SubscriptionHistory.objects.create(
                    subscription=subscription,
                    change_type=change_type,
                    previous_plan=old_plan,
                    new_plan=payment_transaction.plan,
                    changed_by=request.user,
                    transaction=payment_transaction,
                    reason=f'Payment completed for {payment_transaction.plan.name}'
                )
            
            # Update subscription with Paystack data
            subscription_data = verify_response['data'].get('subscription', {})
            customer_data = verify_response['data'].get('customer', {})
            
            subscription.paystack_subscription_code = subscription_data.get('subscription_code', '')
            subscription.paystack_customer_code = customer_data.get('customer_code', '')
            subscription.email_token = subscription_data.get('email_token', '')
            
            # Calculate next payment date based on billing interval
            if payment_transaction.plan.billing_interval == SubscriptionPlan.BillingInterval.MONTHLY:
                subscription.next_payment_date = timezone.now() + timedelta(days=30)
            elif payment_transaction.plan.billing_interval == SubscriptionPlan.BillingInterval.SEMI_ANNUAL:
                subscription.next_payment_date = timezone.now() + timedelta(days=180)
            elif payment_transaction.plan.billing_interval == SubscriptionPlan.BillingInterval.ANNUAL:
                subscription.next_payment_date = timezone.now() + timedelta(days=365)
            
            subscription.save()
            payment_transaction.subscription = subscription
            payment_transaction.save()
        
        return Response({
            'message': 'Payment successful! Subscription activated.',
            'subscription': CompanySubscriptionSerializer(subscription).data
        })


@method_decorator(csrf_exempt, name='dispatch')
class PaystackWebhookViewSet(viewsets.ViewSet):
    """
    ViewSet for handling Paystack webhooks.
    """
    permission_classes = [permissions.AllowAny]
    
    @action(detail=False, methods=['post'])
    def create(self, request):
        """
        Handle incoming Paystack webhooks.
        """
        logger.info(f"[WEBHOOK] Received request from {request.META.get('REMOTE_ADDR')}")
        
        # Verify webhook signature
        signature = request.headers.get('x-paystack-signature', '')
        raw_body = request.body
        
        if not PaystackService().api.verify_webhook_signature(raw_body, signature):
            logger.info("[WEBHOOK] [INFO] Invalid webhook signature received")
            return Response({'error': 'Invalid signature'}, status=status.HTTP_401_UNAUTHORIZED)
        
        logger.info("[WEBHOOK] [SUCCESS] Signature verified")
        
        # Parse webhook data
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            logger.error("[WEBHOOK] [ERROR] Invalid JSON in webhook body")
            return Response({'error': 'Invalid JSON'}, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = PaymentWebhookSerializer(data=payload)
        if not serializer.is_valid():
            logger.error(f"[WEBHOOK] [ERROR] Invalid webhook payload: {serializer.errors}")
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        event = serializer.validated_data['event']
        data = serializer.validated_data['data']
        
        logger.info(f"[WEBHOOK] [INFO] Event: {event}")
        
        # Handle webhook events
        try:
            if event == 'charge.success':
                logger.info(f"[WEBHOOK] Handling: charge.success")
                self._handle_charge_success(data)
            elif event == 'subscription.create':
                logger.info(f"[WEBHOOK] Handling: subscription.create")
                self._handle_subscription_create(data)
            elif event == 'subscription.disable':
                logger.info(f"[WEBHOOK] Handling: subscription.disable")
                self._handle_subscription_disable(data)
            elif event == 'invoice.payment_failed':
                logger.info(f"[WEBHOOK] Handling: invoice.payment_failed")
                self._handle_invoice_failed(data)
            elif event == 'invoice.update':
                logger.info(f"[WEBHOOK] Handling: invoice.update")
                self._handle_invoice_update(data)
            
            logger.info(f"[WEBHOOK] [SUCCESS] Event {event} processed successfully")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] Error processing webhook event {event}: {str(e)}", exc_info=True)
        
        logger.info(f"[WEBHOOK] Returning 200 OK")
        return Response({'status': 'ok'})
    
    def _handle_charge_success(self, data):
        """Handle successful charge webhook - Create/Update subscription with detailed logging"""
        reference = data.get('reference', '')
        logger.info(f"[WEBHOOK] START: Processing charge.success for reference: {reference}")
        logger.info(f"[WEBHOOK] Payload: {data}")
        
        try:
            # Get the transaction
            transaction = PaymentTransaction.objects.get(reference=reference)
            logger.info(f"[WEBHOOK] Found transaction: {transaction.reference}")
            logger.info(f"[WEBHOOK]   Status: {transaction.status}")
            logger.info(f"[WEBHOOK]   Type: {transaction.transaction_type}")
            logger.info(f"[WEBHOOK]   Already linked to subscription: {transaction.subscription_id}")
            
            # Update transaction status
            if transaction.status != PaymentTransaction.TransactionStatus.SUCCESS:
                transaction.status = PaymentTransaction.TransactionStatus.SUCCESS
                transaction.paystack_response = data
                transaction.save()
                logger.info(f"[WEBHOOK] [SUCCESS] Updated transaction status to SUCCESS")
            else:
                logger.info(f"[WEBHOOK] Transaction already SUCCESS")
            
            # Get company and plan
            company = transaction.company
            plan = transaction.plan
            logger.info(f"[WEBHOOK] Company: {company.company_name} (ID: {company.id})")
            logger.info(f"[WEBHOOK] Plan: {plan.name} (ID: {plan.id})")
            
            # Get existing subscription
            try:
                subscription = company.subscription
                is_new_subscription = False
                logger.info(f"[WEBHOOK] Found existing subscription: {subscription.id}")
                logger.info(f"[WEBHOOK]   Current plan: {subscription.plan.name if subscription.plan else 'None'}")
            except CompanySubscription.DoesNotExist:
                subscription = None
                is_new_subscription = True
                logger.info(f"[WEBHOOK] No existing subscription - will create new")
            
            # Determine transaction type
            is_upgrade = transaction.transaction_type == PaymentTransaction.TransactionType.UPGRADE
            is_downgrade = transaction.transaction_type == PaymentTransaction.TransactionType.DOWNGRADE
            is_new_sub_type = transaction.transaction_type == PaymentTransaction.TransactionType.NEW_SUBSCRIPTION
            
            if is_upgrade:
                logger.info(f"[WEBHOOK] [UPGRADE] UPGRADE detected")
            elif is_downgrade:
                logger.info(f"[WEBHOOK] [DOWNGRADE] DOWNGRADE detected")
            elif is_new_sub_type:
                logger.info(f"[WEBHOOK] [NEW] NEW SUBSCRIPTION detected")
            
            # Process subscription - ALWAYS process, regardless of whether transaction.subscription is set
            logger.info(f"[WEBHOOK] Processing subscription update...")
            
            if is_new_subscription:
                # Create new subscription
                subscription = CompanySubscription.objects.create(
                    company=company,
                    plan=plan,
                    status=CompanySubscription.SubscriptionStatus.ACTIVE,
                    start_date=timezone.now()
                )
                logger.info(f"[WEBHOOK] [SUCCESS] Created NEW subscription: {subscription.id}")
            else:
                # Update existing subscription
                old_plan = subscription.plan
                subscription.plan = plan
                subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
                subscription.start_date = timezone.now()
                
                # Cancel any pending downgrade since user has upgraded/changed plan
                if subscription.has_pending_downgrade():
                    subscription.cancel_scheduled_downgrade()
                    logger.info(f"[WEBHOOK] [SUCCESS] Cancelled pending downgrade")
                
                subscription.save()
                logger.info(f"[WEBHOOK] [SUCCESS] Updated EXISTING subscription: {subscription.id}")
                logger.info(f"[WEBHOOK]   Old plan: {old_plan.name if old_plan else 'None'}")
                logger.info(f"[WEBHOOK]   New plan: {plan.name}")
                
                # Record history for upgrade/downgrade
                if is_upgrade or is_downgrade:
                    change_type = SubscriptionHistory.ChangeType.UPGRADED if is_upgrade else SubscriptionHistory.ChangeType.DOWNGRADED
                    history = SubscriptionHistory.objects.create(
                        subscription=subscription,
                        change_type=change_type,
                        previous_plan=old_plan,
                        new_plan=plan,
                        transaction=transaction,
                        reason=f'Payment received via webhook for {"upgrade" if is_upgrade else "downgrade"}'
                    )
                    logger.info(f"[WEBHOOK] [SUCCESS] Created history record: {history.id} (Type: {change_type})")
            
            # Calculate next payment date
            logger.info(f"[WEBHOOK] Calculating next payment date...")
            if plan.billing_interval == SubscriptionPlan.BillingInterval.MONTHLY:
                subscription.next_payment_date = timezone.now() + timedelta(days=30)
                logger.info(f"[WEBHOOK] Next payment: +30 days (Monthly)")
            elif plan.billing_interval == SubscriptionPlan.BillingInterval.SEMI_ANNUAL:
                subscription.next_payment_date = timezone.now() + timedelta(days=180)
                logger.info(f"[WEBHOOK] Next payment: +180 days (6-Month)")
            elif plan.billing_interval == SubscriptionPlan.BillingInterval.ANNUAL:
                subscription.next_payment_date = timezone.now() + timedelta(days=365)
                logger.info(f"[WEBHOOK] Next payment: +365 days (Annual)")
            
            subscription.save()
            logger.info(f"[WEBHOOK] [SUCCESS] Saved subscription with next payment date: {subscription.next_payment_date}")
            
            # Link transaction to subscription if not already linked
            if not transaction.subscription:
                transaction.subscription = subscription
                transaction.save()
                logger.info(f"[WEBHOOK] [SUCCESS] Linked transaction to subscription: {subscription.id}")
            else:
                logger.info(f"[WEBHOOK] Transaction already linked to subscription")
            
            logger.info(f"[WEBHOOK] [COMPLETE] Successfully processed charge.success for {reference}")
            logger.info(f"[WEBHOOK] END\n")
            
        except PaymentTransaction.DoesNotExist:
            logger.error(f"[WEBHOOK] [ERROR] Transaction not found for reference: {reference}")
            logger.error(f"[WEBHOOK] END (ERROR)\n")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] ERROR processing charge.success: {str(e)}", exc_info=True)
            logger.error(f"[WEBHOOK] END (ERROR)\n")
    
    def _handle_subscription_create(self, data):
        """Handle subscription creation webhook with detailed logging"""
        logger.info(f"[WEBHOOK] START: Processing subscription.create")
        logger.info(f"[WEBHOOK] Payload: {data}")
        
        customer_code = data.get('customer', {}).get('customer_code', '')
        subscription_code = data.get('subscription_code', '')
        email_token = data.get('email_token', '')
        
        logger.info(f"[WEBHOOK] Customer code: {customer_code}")
        logger.info(f"[WEBHOOK] Subscription code: {subscription_code}")
        
        try:
            subscription = CompanySubscription.objects.get(paystack_customer_code=customer_code)
            logger.info(f"[WEBHOOK] Found subscription: {subscription.id}")
            
            subscription.paystack_subscription_code = subscription_code
            subscription.email_token = email_token
            subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
            subscription.save()
            logger.info(f"[WEBHOOK] [SUCCESS] Updated subscription codes for customer {customer_code}")
            logger.info(f"[WEBHOOK] END\n")
        except CompanySubscription.DoesNotExist:
            logger.warning(f"[WEBHOOK] [WARNING] No subscription found for customer_code {customer_code}")
            logger.info(f"[WEBHOOK] END (WARNING)\n")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] ERROR processing subscription.create: {str(e)}", exc_info=True)
            logger.info(f"[WEBHOOK] END (ERROR)\n")
    
    def _handle_subscription_disable(self, data):
        """Handle subscription cancellation webhook with detailed logging"""
        logger.info(f"[WEBHOOK] START: Processing subscription.disable")
        logger.info(f"[WEBHOOK] Payload: {data}")
        
        subscription_code = data.get('subscription_code', '')
        logger.info(f"[WEBHOOK] Subscription code: {subscription_code}")
        
        try:
            subscription = CompanySubscription.objects.get(
                paystack_subscription_code=subscription_code
            )
            logger.info(f"[WEBHOOK] Found subscription: {subscription.id}")
            logger.info(f"[WEBHOOK] Current status: {subscription.status}")
            logger.info(f"[WEBHOOK] Current plan: {subscription.plan.name}")
            
            # Get Free plan
            free_plan = SubscriptionPlan.objects.get(plan_type=SubscriptionPlan.PlanType.FREE)
            
            # Revert subscription to Free plan
            subscription.plan = free_plan
            subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
            subscription.start_date = timezone.now()
            subscription.save()
            
            logger.info(f"[WEBHOOK] [SUCCESS] Reverted subscription to Free plan")
            logger.info(f"[WEBHOOK] New plan: {free_plan.name}")
            logger.info(f"[WEBHOOK] New status: ACTIVE")
            logger.info(f"[WEBHOOK] END\n")
        except CompanySubscription.DoesNotExist:
            logger.warning(f"[WEBHOOK] [WARNING] No subscription found for code {subscription_code}")
            logger.info(f"[WEBHOOK] END (WARNING)\n")
        except SubscriptionPlan.DoesNotExist:
            logger.error(f"[WEBHOOK] [ERROR] Free plan not found when reverting subscription")
            logger.info(f"[WEBHOOK] END (ERROR)\n")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] ERROR processing subscription.disable: {str(e)}", exc_info=True)
            logger.info(f"[WEBHOOK] END (ERROR)\n")
    
    def _handle_invoice_failed(self, data):
        """Handle failed payment webhook with detailed logging"""
        logger.info(f"[WEBHOOK] START: Processing invoice.payment_failed")
        logger.info(f"[WEBHOOK] Payload: {data}")
        
        subscription_code = data.get('subscription', {}).get('subscription_code', '')
        logger.info(f"[WEBHOOK] Subscription code: {subscription_code}")
        
        try:
            subscription = CompanySubscription.objects.get(
                paystack_subscription_code=subscription_code
            )
            logger.info(f"[WEBHOOK] Found subscription: {subscription.id}")
            logger.info(f"[WEBHOOK] Current status: {subscription.status}")
            logger.info(f"[WEBHOOK] Current plan: {subscription.plan.name}")
            
            # Get Free plan
            free_plan = SubscriptionPlan.objects.get(plan_type=SubscriptionPlan.PlanType.FREE)
            
            # Revert subscription to Free plan due to payment failure
            subscription.plan = free_plan
            subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
            subscription.start_date = timezone.now()
            subscription.save()
            
            logger.warning(f"[WEBHOOK] [WARNING] Payment failed - Reverted subscription to Free plan")
            logger.info(f"[WEBHOOK] New plan: {free_plan.name}")
            logger.info(f"[WEBHOOK] New status: ACTIVE")
            logger.info(f"[WEBHOOK] END\n")
        except CompanySubscription.DoesNotExist:
            logger.warning(f"[WEBHOOK] [WARNING] No subscription found for code {subscription_code}")
            logger.info(f"[WEBHOOK] END (WARNING)\n")
        except SubscriptionPlan.DoesNotExist:
            logger.error(f"[WEBHOOK] [ERROR] Free plan not found when reverting subscription")
            logger.info(f"[WEBHOOK] END (ERROR)\n")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] ERROR processing invoice.payment_failed: {str(e)}", exc_info=True)
            logger.info(f"[WEBHOOK] END (ERROR)\n")
    
    def _handle_invoice_update(self, data):
        """Handle invoice update webhook with detailed logging"""
        logger.info(f"[WEBHOOK] START: Processing invoice.update")
        logger.info(f"[WEBHOOK] Payload: {data}")
        logger.info(f"[WEBHOOK] END\n")


class SubscriptionHistoryViewSet(ListModelMixin, RetrieveModelMixin, GenericDotsViewSet):
    """
    ViewSet for subscription history (read-only).
    """
    serializer_class = SubscriptionHistorySerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['change_type', 'reason']
    ordering_fields = ['created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        """Filter history based on user role"""
        if self.request.user.is_staff:
            return SubscriptionHistory.objects.select_related(
                'subscription__company', 'previous_plan', 'new_plan', 'changed_by'
            ).all()
        elif hasattr(self.request.user, 'company'):
            return SubscriptionHistory.objects.filter(
                subscription__company=self.request.user.company
            ).select_related('previous_plan', 'new_plan', 'changed_by')
        else:
            return SubscriptionHistory.objects.none()


class AdminDashboardViewSet(GenericDotsViewSet):
    """
    ViewSet for admin dashboard statistics.
    """
    permission_classes = [permissions.IsAdminUser]
    
    @action(detail=False, methods=['get'])
    def subscription_stats(self, request):
        """
        Get subscription statistics for admin dashboard.
        """
        # Get subscription counts by status
        subscription_stats = CompanySubscription.objects.aggregate(
            total=Count('id'),
            active=Count('id', filter=Q(status=CompanySubscription.SubscriptionStatus.ACTIVE)),
            cancelled=Count('id', filter=Q(status=CompanySubscription.SubscriptionStatus.CANCELLED))
        )
        
        # Get revenue statistics
        revenue_stats = PaymentTransaction.objects.filter(
            status=PaymentTransaction.TransactionStatus.SUCCESS
        ).aggregate(
            total_revenue=Sum('amount'),
            monthly_revenue=Sum(
                'amount',
                filter=Q(created_at__gte=timezone.now() - timedelta(days=30))
            )
        )
        
        # Get plan distribution
        plan_distribution = {}
        for plan in SubscriptionPlan.objects.all():
            count = CompanySubscription.objects.filter(
                plan=plan,
                status=CompanySubscription.SubscriptionStatus.ACTIVE
            ).count()
            plan_distribution[plan.name] = count
        
        # Get billing interval distribution
        billing_distribution = {}
        for interval_choice in SubscriptionPlan.BillingInterval.choices:
            interval = interval_choice[0]
            count = CompanySubscription.objects.filter(
                plan__billing_interval=interval,
                status=CompanySubscription.SubscriptionStatus.ACTIVE
            ).count()
            billing_distribution[interval_choice[1]] = count
        
        stats_data = {
            'total_subscriptions': subscription_stats['total'] or 0,
            'active_subscriptions': subscription_stats['active'] or 0,
            'cancelled_subscriptions': subscription_stats['cancelled'] or 0,
            'total_revenue': revenue_stats['total_revenue'] or Decimal('0'),
            'monthly_revenue': revenue_stats['monthly_revenue'] or Decimal('0'),
            'plan_distribution': plan_distribution,
            'billing_interval_distribution': billing_distribution
        }
        
        serializer = CompanySubscriptionStatsSerializer(stats_data)
        return Response(serializer.data)