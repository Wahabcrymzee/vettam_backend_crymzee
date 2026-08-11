from django.contrib.auth import get_user_model
from rest_framework import permissions

User = get_user_model()


class IsEmployee(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.EMPLOYEE


class IsEmployer(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.EMPLOYER


class IsEmployeeOrEmployer(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role in (User.Role.EMPLOYEE, User.Role.EMPLOYER)


class IsAdmin(permissions.BasePermission):
    message = {"permission": ["You don't have permissions"]}

    def has_permission(self, request, view):
        if not getattr(request.user, "role", False):
            return False
        return request.user.role == User.Role.ADMIN


class IsDjangoStaffUser(permissions.BasePermission):
    """Permission class to allow only Django staff/admin users to access endpoints."""
    message = {"permission": ["You must be logged in as a Django admin user to access this."]}

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)


class HasPlanFeature(permissions.BasePermission):
    """
    Permission class to check if the authenticated user's company subscription
    has access to a specific plan feature.
    
    Usage in a view:
        permission_classes = [IsAuthenticated, HasPlanFeature('employment_history_tracking')]
    
    Or dynamically:
        permission_classes = [IsAuthenticated]
        def get_permissions(self):
            perms = super().get_permissions()
            feature = self.kwargs.get('feature', None)
            if feature:
                perms.append(HasPlanFeature(feature))
            return perms
    """
    message = {"permission": ["This feature is not available in your current plan."]}

    def __init__(self, feature_name=None):
        """
        Initialize with the feature name to check.
        
        Args:
            feature_name: The feature to require access to (e.g., 'employment_history_tracking')
        """
        super().__init__()
        self.feature_name = feature_name

    def has_permission(self, request, view):
        """
        Check if the user's company has access to the required feature.
        """
        if not request.user or not request.user.is_authenticated:
            return False

        # Try to get company from user (employer/admin user)
        company = getattr(request.user, "company", None)
        
        # If no company directly on user, try to get it through the user's profile
        if not company:
            employer_profile = getattr(request.user, "employer_profile", None)
            if employer_profile:
                company = employer_profile.company
        
        if not company:
            return False

        subscription = getattr(company, "subscription", None)
        if not subscription:
            return False

        # If no specific feature is required, allow access
        if not self.feature_name:
            return True

        # Check if subscription has the required feature
        return subscription.has_access(self.feature_name)

