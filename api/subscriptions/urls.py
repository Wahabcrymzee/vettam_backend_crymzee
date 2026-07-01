"""
URL patterns for subscription management in VettamHR.
Defines API endpoints for plans, subscriptions, payments, and webhooks.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.permissions import AllowAny

from api.subscriptions.views import (
    SubscriptionPlanViewSet,
    CompanySubscriptionViewSet,
    PaymentViewSet,
    PaystackWebhookViewSet,
    SubscriptionHistoryViewSet,
    AdminDashboardViewSet
)

# Create router for ViewSets
router = DefaultRouter()
router.register(r'plans', SubscriptionPlanViewSet, basename='subscriptionplan')
router.register(r'subscriptions', CompanySubscriptionViewSet, basename='companysubscription')
router.register(r'payments', PaymentViewSet, basename='paymenttransaction')
router.register(r'history', SubscriptionHistoryViewSet, basename='subscriptionhistory')
router.register(r'admin', AdminDashboardViewSet, basename='admindashboard')

# Create custom views for public endpoints
class PublicSubscriptionPlanViewSet(SubscriptionPlanViewSet):
    """Subscription plans viewset with public read access"""
    permission_classes = [AllowAny]

# Define URL patterns
urlpatterns = [
    # Webhook endpoint (must be accessible without authentication)
    path('webhook/', PaystackWebhookViewSet.as_view({'post': 'create'}), name='paystack-webhook'),
    
    # Employer-specific endpoints - PUBLIC PLANS (no auth required)
    path('employer/plans/', PublicSubscriptionPlanViewSet.as_view({
        'get': 'list'
    }), name='employer-plans'),
    path('employer/plans/by-type/', PublicSubscriptionPlanViewSet.as_view({
        'get': 'by_plan_type'
    }), name='employer-plans-by-type'),
    path('employer/plans/comparison/', SubscriptionPlanViewSet.as_view({
        'get': 'comparison'
    }), name='employer-plans-comparison'),
    path('employer/subscription/', CompanySubscriptionViewSet.as_view({
        'get': 'current'
    }), name='employer-current-subscription'),
    path('employer/subscription/upgrade/', CompanySubscriptionViewSet.as_view({
        'post': 'upgrade'
    }), name='employer-upgrade-subscription'),
    path('employer/subscription/cancel/', CompanySubscriptionViewSet.as_view({
        'post': 'cancel'
    }), name='employer-cancel-subscription'),
    path('employer/subscription/cancel-downgrade/', CompanySubscriptionViewSet.as_view({
        'post': 'cancel_downgrade'
    }), name='employer-cancel-downgrade'),
    path('employer/payments/initialize/', PaymentViewSet.as_view({
        'post': 'initialize'
    }), name='employer-initialize-payment'),
    path('employer/payments/verify/', PaymentViewSet.as_view({
        'post': 'verify'
    }), name='employer-verify-payment'),
    path('employer/payments/history/', PaymentViewSet.as_view({
        'get': 'list'
    }), name='employer-payment-history'),
    
    # Admin-specific endpoints
    path('admin/dashboard/stats/', AdminDashboardViewSet.as_view({
        'get': 'subscription_stats'
    }), name='admin-subscription-stats'),
    path('admin/plans/', SubscriptionPlanViewSet.as_view({
        'get': 'list',
        'post': 'create'
    }), name='admin-plans'),
    path('admin/plans/<int:pk>/', SubscriptionPlanViewSet.as_view({
        'get': 'retrieve',
        'put': 'update',
        'patch': 'partial_update',
        'delete': 'destroy'
    }), name='admin-plan-detail'),
    path('admin/subscriptions/', CompanySubscriptionViewSet.as_view({
        'get': 'list'
    }), name='admin-subscriptions'),
    path('admin/subscriptions/<int:pk>/', CompanySubscriptionViewSet.as_view({
        'get': 'retrieve'
    }), name='admin-subscription-detail'),
    path('admin/transactions/', PaymentViewSet.as_view({
        'get': 'list'
    }), name='admin-transactions'),
    path('admin/transactions/<int:pk>/', PaymentViewSet.as_view({
        'get': 'retrieve'
    }), name='admin-transaction-detail'),
]

# Add app name for namespace
app_name = 'subscriptions'
