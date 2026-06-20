from django.urls import path, include
from rest_framework.routers import DefaultRouter
from api.notifications.views import UserNotificationViewSets

# Create router for automatic URL registration
router = DefaultRouter()
router.register(r'', UserNotificationViewSets, basename='notification')

urlpatterns = [
    path('', include(router.urls)),
]
