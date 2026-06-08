from django.utils import timezone
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin
from api.core.utils import DotsValidationError
from api.admins.permissions import IsAdminUser
from api.admins.serializers.auth import AdminMeSerializer


class AdminMeViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    """
    Admin Me endpoint - returns current admin's profile and permissions.
    
    GET /api/admin/me/
    """
    serializer_class = AdminMeSerializer
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get_object(self):
        """Return the current admin's profile"""
        admin_profile = getattr(self.request.user, "admin_profile", None)
        
        if not admin_profile:
            raise DotsValidationError(
                {"admin_profile": ["Admin profile not found. Contact system administrator."]}
            )
            
        if not admin_profile.is_active:
            raise DotsValidationError(
                {"admin_profile": ["Admin account is deactivated. Contact system administrator."]}
            )
            
        return admin_profile

    def retrieve(self, request, *args, **kwargs):
        """
        Override retrieve to update last_login_at timestamp
        """
        admin_profile = self.get_object()
        
        # Update last login timestamp
        admin_profile.last_login_at = timezone.now()
        admin_profile.save(update_fields=["last_login_at"])
        
        serializer = self.get_serializer(admin_profile)
        return helper.SuccessResponse(serializer.data)