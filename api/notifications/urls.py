from django.urls import include, path
from fcm_django.api.rest_framework import FCMDeviceAuthorizedViewSet
from rest_framework.routers import DefaultRouter

from api.notifications.views import UserNotificationViewSets

router = DefaultRouter()
router.register(r"", UserNotificationViewSets, basename="notification")
router.register(r"user/devices", FCMDeviceAuthorizedViewSet, basename="firebase")

urlpatterns = [
    path("", include(router.urls)),
]
