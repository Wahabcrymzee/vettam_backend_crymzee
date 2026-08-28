"""
Views for subscription management in VettamHR.
Handles subscription plans, payments, and subscription lifecycle for both admin and employers.
"""

import json
import uuid
import logging
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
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
from api.subscriptions.services.plan_change import change_subscription_plan, PlanChangeError
from api.notifications.services import notify_user
from api.notifications.models import Notification

logger = logging.getLogger(__name__)


def _promotional_cap_payload():
    """Reusable payload for frontend visibility and validation responses."""
    taken = SubscriptionPlan.get_promotional_taken_count()
    limit = SubscriptionPlan.get_promotional_limit()
    remaining = max(limit - taken, 0)
    return {
        'taken': taken,
        'limit': limit,
        'remaining': remaining,
        'reached': taken >= limit,
    }


def _extract_paystack_error(response: dict) -> dict:
    """Normalize Paystack error payload into a user-actionable structure."""
    error_message = response.get('message') or 'Payment provider error'
    next_step = None
    code = None
    status_code = status.HTTP_502_BAD_GATEWAY

    details = response.get('details')
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except json.JSONDecodeError:
            details = None

    if isinstance(details, dict):
        error_message = details.get('message') or error_message
        meta = details.get('meta') or {}
        if isinstance(meta, dict):
            next_step = meta.get('nextStep')
        code = details.get('code')
        if details.get('type') == 'validation_error' or code in {'invalid_params', 'invalid_amount'}:
            status_code = status.HTTP_400_BAD_REQUEST

    if not code:
        code = response.get('code')

    return {
        'status_code': status_code,
        'error': error_message,
        'next_step': next_step,
        'code': code,
    }


def _is_paid_plan(plan: SubscriptionPlan) -> bool:
    return plan.plan_type != SubscriptionPlan.PlanType.FREE


def _is_trial_eligible(subscription: CompanySubscription, new_plan: SubscriptionPlan) -> bool:
    """Only first transition from free -> paid should enter trial flow."""
    if not _is_paid_plan(new_plan):
        return False
    current_plan = subscription.plan
    if not current_plan or current_plan.plan_type != SubscriptionPlan.PlanType.FREE:
        return False

    has_prior_successful_paid_txn = PaymentTransaction.objects.filter(
        company=subscription.company,
        status=PaymentTransaction.TransactionStatus.SUCCESS,
        plan__isnull=False,
    ).exclude(plan__plan_type=SubscriptionPlan.PlanType.FREE).exists()
    return not has_prior_successful_paid_txn


def _build_trial_config_payload() -> dict:
    """Expose trial configuration values needed by the frontend."""
    return {
        'trial_enabled': bool(getattr(settings, 'TRIAL_ENABLED', True)),
        'trial_period_days': int(getattr(settings, 'TRIAL_PERIOD_DAYS', 30)),
        'trial_authorization_setup_amount_naira': getattr(
            settings,
            'TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA',
            '50',
        ),
        'trial_payment_retry_limit': int(getattr(settings, 'TRIAL_PAYMENT_RETRY_LIMIT', 3)),
        'trial_payment_retry_interval_hours': int(getattr(settings, 'TRIAL_PAYMENT_RETRY_INTERVAL_HOURS', 24)),
        'trial_billing_hour': int(getattr(settings, 'TRIAL_BILLING_HOUR', 2)),
    }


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
        """Get plans for the current action.

        - list/retrieve: return all plans so clients can see active and inactive states.
        - admin mutations: allow fetching inactive plans so they can be reactivated.
        - other actions: keep active-only behavior for plan selection flows.
        """
        queryset = SubscriptionPlan.objects.all().order_by('plan_type', 'billing_interval')
        if self.action in ['list', 'retrieve']:
            return queryset
        if self.action in ['update', 'partial_update', 'destroy'] and self.request.user.is_staff:
            return queryset
        return queryset.filter(is_active=True)

    def list(self, request, *args, **kwargs):
        """Return plans and, for employer signup flows, trial metadata needed by the frontend."""
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(
            queryset,
            many=True,
            context={**self.get_serializer_context(), 'promotional_stats': _promotional_cap_payload()},
        )

        request_path = getattr(request, 'path', '')
        is_employer_plans_endpoint = request_path in {'/api/subscriptions/employer/plans/', '/api/subscriptions/employer/plans'}
        is_admin_plans_endpoint = request_path in {'/api/subscriptions/admin/plans/', '/api/subscriptions/admin/plans'}

        if is_employer_plans_endpoint or is_admin_plans_endpoint:
            return Response({
                'plans': serializer.data,
                **_build_trial_config_payload(),
            })

        return Response(serializer.data)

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
        
        # Categorize plans as upgrades or downgrades based on plan hierarchy
        upgrade_options = SubscriptionPlan.get_upgrade_options(current_plan)
        downgrade_options = SubscriptionPlan.get_downgrade_options(current_plan)
        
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
        
        All decision-making (upgrade vs downgrade vs lateral switch), locking, and
        state mutation is delegated to `change_subscription_plan()` in
        `api.subscriptions.services.plan_change` — this view is only responsible for
        request/response translation.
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

        if _is_trial_eligible(subscription, new_plan):
            if new_plan.plan_type == SubscriptionPlan.PlanType.PROMOTIONAL:
                if not SubscriptionPlan.can_company_subscribe_promotional(company.id):
                    promo = _promotional_cap_payload()
                    return Response({
                        'error': 'Promotional plan is no longer available. Limit has been reached.',
                        'promotional_subscriptions_taken': promo['taken'],
                        'promotional_max_subscriptions': promo['limit'],
                        'promotional_remaining_slots': promo['remaining'],
                    }, status=status.HTTP_400_BAD_REQUEST)

            reference = f"TRIAL-AUTH-{company.id}-{uuid.uuid4().hex[:12].upper()}"
            paystack_service = PaystackService()
            verification_amount = new_plan.price if new_plan.plan_type == SubscriptionPlan.PlanType.PROMOTIONAL else paystack_service.get_trial_authorization_setup_amount()
            payment_transaction = PaymentTransaction.objects.create(
                reference=reference,
                company=company,
                subscription=subscription,
                plan=new_plan,
                amount=verification_amount,
                transaction_type=PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP,
                initiated_by=request.user,
            )

            payment_response = paystack_service.initialize_trial_authorization(
                company=company,
                plan=new_plan,
                user_email=request.user.email,
                reference=reference,
                callback_url=serializer.validated_data.get('callback_url'),
                amount_naira=verification_amount,
            )

            if not payment_response.get('status'):
                payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
                payment_transaction.save(update_fields=['status', 'updated_at'])
                paystack_error = _extract_paystack_error(payment_response)
                logger.warning(
                    "Trial authorization setup failed reference=%s company_id=%s provider_code=%s error=%s next_step=%s",
                    reference,
                    company.id,
                    paystack_error.get('code'),
                    paystack_error.get('error'),
                    paystack_error.get('next_step'),
                )
                response_body = {
                    'error': paystack_error['error'],
                    'message': 'Payment method setup failed.',
                }
                if paystack_error['next_step']:
                    response_body['next_step'] = paystack_error['next_step']
                if paystack_error['code']:
                    response_body['provider_code'] = paystack_error['code']
                return Response(response_body, status=paystack_error['status_code'])

            trial_days = int(getattr(settings, 'TRIAL_PERIOD_DAYS', 30))
            trial_ends_at = timezone.now() + timedelta(days=trial_days)
            return Response({
                'message': 'Card verified. Complete checkout to start your free trial.',
                'trial_setup': True,
                'trial_period_days': trial_days,
                'trial_ends_at': trial_ends_at,
                'access_code': payment_response['data']['access_code'],
                'authorization_url': payment_response['data']['authorization_url'],
                'reference': reference,
            })
        
        try:
            result = change_subscription_plan(
                subscription_id=subscription.id,
                new_plan=new_plan,
                user=request.user,
                callback_url=serializer.validated_data.get('callback_url'),
            )
        except PlanChangeError as exc:
            error_body = {'error': exc.code, 'message': exc.message, **exc.extra}
            return Response(error_body, status=exc.http_status)
        
        return Response(result.payload)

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
        
        cancellable_statuses = {
            CompanySubscription.SubscriptionStatus.ACTIVE,
            CompanySubscription.SubscriptionStatus.TRIAL,
        }
        if subscription.status not in cancellable_statuses:
            return Response({
                'error': 'Only active or trial subscriptions can be cancelled'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Cancel with Paystack if subscription code exists
        if subscription.status != CompanySubscription.SubscriptionStatus.TRIAL and subscription.paystack_subscription_code and subscription.email_token:
            paystack_service = PaystackService()
            cancel_response = paystack_service.api.cancel_subscription(
                subscription.paystack_subscription_code,
                subscription.email_token
            )
            
            if not cancel_response.get('status'):
                return Response({
                    'error': 'Failed to cancel subscription with payment provider. Please contact support.'
                }, status=status.HTTP_502_BAD_GATEWAY)
        
        # Update subscription status. Row-locked + re-checked inside the transaction
        # so a concurrent upgrade/downgrade/webhook can't race this cancellation.
        with transaction.atomic():
            subscription = CompanySubscription.objects.select_for_update().get(id=subscription.id)
            if subscription.status not in cancellable_statuses:
                return Response({
                    'error': 'Only active or trial subscriptions can be cancelled'
                }, status=status.HTTP_400_BAD_REQUEST)
            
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

        if plan.plan_type == SubscriptionPlan.PlanType.PROMOTIONAL:
            if not SubscriptionPlan.can_company_subscribe_promotional(company.id):
                promo = _promotional_cap_payload()
                return Response({
                    'error': 'Promotional plan is no longer available. Limit has been reached.',
                    'promotional_subscriptions_taken': promo['taken'],
                    'promotional_max_subscriptions': promo['limit'],
                    'promotional_remaining_slots': promo['remaining'],
                }, status=status.HTTP_400_BAD_REQUEST)
        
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
        
        # Payment successful - activate subscription or start trial
        with transaction.atomic():
            payment_transaction = PaymentTransaction.objects.select_for_update().get(id=payment_transaction.id)

            if payment_transaction.transaction_type == PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP:
                authorization = verify_response['data'].get('authorization', {})
                if not authorization.get('reusable'):
                    payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
                    payment_transaction.paystack_response = verify_response['data']
                    payment_transaction.save()
                    return Response({
                        'error': 'Card authorization is not reusable. Please use another card.',
                    }, status=status.HTTP_400_BAD_REQUEST)

                company_subscription, _ = CompanySubscription.objects.select_for_update().get_or_create(
                    company=payment_transaction.company,
                    defaults={
                        'plan': payment_transaction.plan,
                        'status': CompanySubscription.SubscriptionStatus.TRIAL,
                    },
                )

                now = timezone.now()
                trial_days = int(getattr(settings, 'TRIAL_PERIOD_DAYS', 30))
                trial_end = now + timedelta(days=trial_days)

                previous_plan = company_subscription.plan
                company_subscription.plan = payment_transaction.plan
                company_subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
                company_subscription.is_trial = True
                company_subscription.is_user_before_trialed = True
                company_subscription.trial_started_at = now
                company_subscription.trial_ends_at = trial_end
                company_subscription.next_billing_date = trial_end
                company_subscription.next_payment_date = trial_end
                company_subscription.start_date = now
                company_subscription.end_date = trial_end
                company_subscription.last_payment_date = None
                company_subscription.trial_charge_retry_count = 0
                company_subscription.next_trial_charge_retry_at = trial_end

                customer_data = verify_response['data'].get('customer', {})
                company_subscription.paystack_customer_code = customer_data.get('customer_code', '')
                company_subscription.authorization_code = authorization.get('authorization_code', '')
                company_subscription.authorization_signature = authorization.get('signature', '')
                company_subscription.payment_brand = authorization.get('brand', '')
                company_subscription.payment_last4 = authorization.get('last4', '')
                company_subscription.payment_exp_month = str(authorization.get('exp_month') or '')
                company_subscription.payment_exp_year = str(authorization.get('exp_year') or '')
                company_subscription.save()

                payment_transaction.status = PaymentTransaction.TransactionStatus.SUCCESS
                payment_transaction.paystack_response = verify_response['data']
                payment_transaction.subscription = company_subscription
                payment_transaction.save()

                SubscriptionHistory.objects.create(
                    subscription=company_subscription,
                    change_type=SubscriptionHistory.ChangeType.CREATED,
                    previous_plan=previous_plan,
                    new_plan=payment_transaction.plan,
                    changed_by=request.user,
                    transaction=payment_transaction,
                    reason=f'Trial started for {payment_transaction.plan.name}',
                )

                try:
                    notify_user(
                        user=request.user,
                        title='Your 30-day trial has started',
                        body=f'You now have full access to {payment_transaction.plan.name}. First charge is due on {trial_end.date()}.',
                        notification_type=Notification.NotificationType.TRIAL_STARTED,
                        ref_id=company_subscription.id,
                        data={
                            'event': 'trial_started',
                            'trial_ends_at': trial_end.isoformat(),
                            'plan_name': payment_transaction.plan.name,
                        },
                        is_priority=True,
                    )
                except Exception:
                    logger.exception('Failed to send trial start notification for company %s', payment_transaction.company_id)

                return Response({
                    'message': 'Trial started successfully.',
                    'subscription': CompanySubscriptionSerializer(company_subscription).data,
                })

            if payment_transaction.plan and payment_transaction.plan.plan_type == SubscriptionPlan.PlanType.PROMOTIONAL:
                if not SubscriptionPlan.can_company_subscribe_promotional(company.id):
                    payment_transaction.status = PaymentTransaction.TransactionStatus.FAILED
                    payment_transaction.save(update_fields=['status', 'updated_at'])
                    promo = _promotional_cap_payload()
                    return Response({
                        'error': 'Promotional plan limit has been reached.',
                        'promotional_subscriptions_taken': promo['taken'],
                        'promotional_max_subscriptions': promo['limit'],
                        'promotional_remaining_slots': promo['remaining'],
                    }, status=status.HTTP_400_BAD_REQUEST)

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

            # Any successful paid activation/switch exits trial mode completely.
            subscription.clear_trial_state()
            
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
            
            # Keep subscription lifecycle dates in sync.
            subscription.next_payment_date = payment_transaction.plan.compute_next_payment_date()
            subscription.next_billing_date = subscription.next_payment_date
            subscription.end_date = subscription.next_payment_date
            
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
        """
        Handle successful charge webhook - Create/Update subscription.
        
        Idempotent by design: Paystack (and most payment providers) may deliver the
        same webhook event more than once. We use `transaction.subscription_id` being
        set as the "fully processed" marker — if a transaction already reached that
        state, we skip re-applying the plan change so a duplicate delivery can never
        double-apply history entries or reset billing dates.
        """
        reference = data.get('reference', '')
        logger.info(f"[WEBHOOK] START: Processing charge.success for reference: {reference}")
        
        try:
            with transaction.atomic():
                # Lock the transaction row so a concurrent duplicate delivery of the
                # same webhook waits here instead of racing us.
                txn = PaymentTransaction.objects.select_for_update().get(reference=reference)
                logger.info(f"[WEBHOOK] Found transaction: {txn.reference} (status={txn.status}, type={txn.transaction_type})")
                
                # Idempotency guard: if this transaction was already fully applied
                # (subscription linked + marked SUCCESS), do nothing further.
                if txn.status == PaymentTransaction.TransactionStatus.SUCCESS and txn.subscription_id:
                    logger.info(f"[WEBHOOK] [SKIP] Transaction {reference} already fully processed. Ignoring duplicate webhook.")
                    return
                
                txn.status = PaymentTransaction.TransactionStatus.SUCCESS
                txn.paystack_response = data
                txn.save()
                
                company = txn.company
                plan = txn.plan

                if plan and plan.plan_type == SubscriptionPlan.PlanType.PROMOTIONAL:
                    if not SubscriptionPlan.can_company_subscribe_promotional(company.id):
                        txn.status = PaymentTransaction.TransactionStatus.FAILED
                        txn.save(update_fields=['status', 'updated_at'])
                        logger.warning(
                            "[WEBHOOK] Promotional limit reached; rejecting reference=%s company=%s plan=%s",
                            reference,
                            company.id,
                            plan.id,
                        )
                        return
                
                try:
                    subscription = CompanySubscription.objects.select_for_update().get(company=company)
                    is_new_subscription = False
                    logger.info(f"[WEBHOOK] Found existing subscription: {subscription.id} (current plan: {subscription.plan.name if subscription.plan else 'None'})")
                except CompanySubscription.DoesNotExist:
                    subscription = None
                    is_new_subscription = True
                    logger.info(f"[WEBHOOK] No existing subscription - will create new")
                
                is_upgrade = txn.transaction_type == PaymentTransaction.TransactionType.UPGRADE
                is_new_sub_type = txn.transaction_type == PaymentTransaction.TransactionType.NEW_SUBSCRIPTION
                is_trial_auth_setup = txn.transaction_type == PaymentTransaction.TransactionType.TRIAL_AUTH_SETUP

                if is_trial_auth_setup:
                    authorization = data.get('authorization', {}) or {}
                    if authorization.get('reusable') is False:
                        txn.status = PaymentTransaction.TransactionStatus.FAILED
                        txn.paystack_response = data
                        txn.save(update_fields=['status', 'paystack_response', 'updated_at'])
                        logger.warning(
                            "[WEBHOOK] Trial authorization for reference=%s is not reusable. Marked as failed.",
                            reference,
                        )
                        return

                    if subscription is None:
                        subscription = CompanySubscription.objects.create(
                            company=company,
                            plan=plan,
                            status=CompanySubscription.SubscriptionStatus.TRIAL,
                        )
                        previous_plan = None
                        logger.info(f"[WEBHOOK] Created trial subscription shell: {subscription.id}")
                    else:
                        previous_plan = subscription.plan

                    now = timezone.now()
                    trial_days = int(getattr(settings, 'TRIAL_PERIOD_DAYS', 30))
                    trial_end = now + timedelta(days=trial_days)

                    subscription.plan = plan
                    subscription.status = CompanySubscription.SubscriptionStatus.TRIAL
                    subscription.is_trial = True
                    subscription.is_user_before_trialed = True
                    subscription.trial_started_at = now
                    subscription.trial_ends_at = trial_end
                    subscription.next_billing_date = trial_end
                    subscription.next_payment_date = trial_end
                    subscription.start_date = now
                    subscription.end_date = trial_end
                    subscription.last_payment_date = None
                    subscription.trial_charge_retry_count = 0
                    subscription.next_trial_charge_retry_at = trial_end

                    customer_data = data.get('customer', {}) or {}
                    subscription.paystack_customer_code = customer_data.get('customer_code', '')
                    subscription.authorization_code = authorization.get('authorization_code', '')
                    subscription.authorization_signature = authorization.get('signature', '')
                    subscription.payment_brand = authorization.get('brand', '')
                    subscription.payment_last4 = authorization.get('last4', '')
                    subscription.payment_exp_month = str(authorization.get('exp_month') or '')
                    subscription.payment_exp_year = str(authorization.get('exp_year') or '')
                    subscription.save()

                    SubscriptionHistory.objects.create(
                        subscription=subscription,
                        change_type=SubscriptionHistory.ChangeType.CREATED,
                        previous_plan=previous_plan,
                        new_plan=plan,
                        changed_by=company.owner_user,
                        transaction=txn,
                        reason=f'Trial started for {plan.name} via webhook',
                    )

                    try:
                        notify_user(
                            user=company.owner_user,
                            title='Your 30-day trial has started',
                            body=f'You now have full access to {plan.name}. First charge is due on {trial_end.date()}.',
                            notification_type=Notification.NotificationType.TRIAL_STARTED,
                            ref_id=subscription.id,
                            data={
                                'event': 'trial_started',
                                'trial_ends_at': trial_end.isoformat(),
                                'plan_name': plan.name,
                            },
                            is_priority=True,
                        )
                    except Exception:
                        logger.exception('Failed to send webhook trial start notification for company %s', company.id)

                    if not txn.subscription_id:
                        txn.subscription = subscription
                        txn.save(update_fields=['subscription', 'updated_at'])

                    logger.info(f"[WEBHOOK] [COMPLETE] Started trial lifecycle for {reference}")
                    return
                
                if is_new_subscription:
                    subscription = CompanySubscription.objects.create(
                        company=company,
                        plan=plan,
                        status=CompanySubscription.SubscriptionStatus.ACTIVE,
                        start_date=timezone.now()
                    )
                    subscription.clear_trial_state()
                    subscription.save(update_fields=[
                        'is_trial',
                        'trial_started_at',
                        'trial_ends_at',
                        'trial_charge_retry_count',
                        'next_trial_charge_retry_at',
                        'updated_at',
                    ])
                    logger.info(f"[WEBHOOK] [SUCCESS] Created NEW subscription: {subscription.id}")
                else:
                    old_plan = subscription.plan
                    subscription.plan = plan
                    subscription.status = CompanySubscription.SubscriptionStatus.ACTIVE
                    subscription.start_date = timezone.now()
                    subscription.clear_trial_state()
                    
                    # An upgrade supersedes any pending scheduled downgrade.
                    if subscription.has_pending_downgrade():
                        subscription.cancel_scheduled_downgrade()
                        logger.info(f"[WEBHOOK] [SUCCESS] Cancelled pending downgrade")
                    
                    subscription.save()
                    logger.info(f"[WEBHOOK] [SUCCESS] Updated subscription {subscription.id}: {old_plan.name if old_plan else 'None'} -> {plan.name}")
                    
                    if is_upgrade:
                        history = SubscriptionHistory.objects.create(
                            subscription=subscription,
                            change_type=SubscriptionHistory.ChangeType.UPGRADED,
                            previous_plan=old_plan,
                            new_plan=plan,
                            transaction=txn,
                            reason='Payment received via webhook for upgrade'
                        )
                        logger.info(f"[WEBHOOK] [SUCCESS] Created history record: {history.id}")
                
                # Centralized billing-cycle calculation (single source of truth on the model).
                subscription.next_payment_date = plan.compute_next_payment_date()
                subscription.next_billing_date = subscription.next_payment_date
                subscription.end_date = subscription.next_payment_date
                subscription.save()
                logger.info(f"[WEBHOOK] Next payment date: {subscription.next_payment_date}")
                
                if not txn.subscription_id:
                    txn.subscription = subscription
                    txn.save()
            
            logger.info(f"[WEBHOOK] [COMPLETE] Successfully processed charge.success for {reference}")
            
        except PaymentTransaction.DoesNotExist:
            logger.error(f"[WEBHOOK] [ERROR] Transaction not found for reference: {reference}")
        except Exception as e:
            logger.error(f"[WEBHOOK] [ERROR] Error processing charge.success: {str(e)}", exc_info=True)
    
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
            subscription.clear_trial_state()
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
            subscription.clear_trial_state()
            subscription.next_payment_date = None
            subscription.next_billing_date = None
            subscription.end_date = None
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
            subscription.clear_trial_state()
            subscription.next_payment_date = None
            subscription.next_billing_date = None
            subscription.end_date = None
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