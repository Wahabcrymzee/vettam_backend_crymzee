from django.contrib.auth import get_user_model
from rest_framework import permissions

User = get_user_model()


class IsAdminUser(permissions.BasePermission):
    """
    Base permission for admin users. 
    Allows access to any user with User.role = ADMIN and an active AdminProfile.
    """
    message = {"permission": ["Admin access required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if request.user.role != User.Role.ADMIN:
            return False
        
        # Check if admin profile exists and is active
        if not hasattr(request.user, "admin_profile"):
            return False
            
        return request.user.admin_profile.is_active


class IsSuperAdmin(permissions.BasePermission):
    """
    Allows access only to Super Admin users.
    """
    message = {"permission": ["Super Admin access required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        return (
            request.user.admin_profile.is_active and
            request.user.admin_profile.admin_role == "super_admin"
        )


class IsAdminOrSuperAdmin(permissions.BasePermission):
    """
    Allows access to Admin and Super Admin users.
    Excludes Dispute Manager.
    """
    message = {"permission": ["Admin or Super Admin access required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        return (
            request.user.admin_profile.is_active and
            request.user.admin_profile.admin_role in ["admin", "super_admin"]
        )


class CanInviteAdmins(permissions.BasePermission):
    """
    Allows Super Admin to invite all roles.
    Allows Admin to invite Admin and Dispute Manager only.
    Denies Dispute Manager from inviting anyone.
    """
    message = {"permission": ["Admin invitation permission required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        admin_profile = request.user.admin_profile
        return (
            admin_profile.is_active and
            admin_profile.admin_role in ["admin", "super_admin"]
        )

    def has_object_permission(self, request, view, obj=None):
        """
        Check if user can invite specific admin role.
        This will be used in the invitation creation logic.
        """
        if not hasattr(request.user, "admin_profile"):
            return False
            
        admin_profile = request.user.admin_profile
        
        # Get target role from request data if creating invitation
        if request.method == "POST" and "admin_role" in request.data:
            target_role = request.data.get("admin_role")
            return admin_profile.can_invite_role(target_role)
            
        return True


class CanViewAnalytics(permissions.BasePermission):
    """
    Allows Super Admin and Admin to view analytics.
    Denies Dispute Manager.
    """
    message = {"permission": ["Analytics access required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        return (
            request.user.admin_profile.is_active and
            request.user.admin_profile.admin_role in ["admin", "super_admin"]
        )


class CanEditStaff(permissions.BasePermission):
    """
    Allows only Super Admin to edit staff information.
    Admin and Dispute Manager get read-only access.
    """
    message = {"permission": ["Staff editing permission required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        # For read operations, allow all admin types
        if request.method in permissions.SAFE_METHODS:
            return request.user.admin_profile.is_active
            
        # For write operations, only Super Admin
        return (
            request.user.admin_profile.is_active and
            request.user.admin_profile.admin_role == "super_admin"
        )


class CanManageDisputes(permissions.BasePermission):
    """
    Allows all admin roles to manage disputes.
    This is the most inclusive admin permission for disputes.
    """
    message = {"permission": ["Dispute management access required"]}

    def has_permission(self, request, view):
        if not request.user or request.user.is_anonymous:
            return False
        
        if not hasattr(request.user, "admin_profile"):
            return False
            
        return request.user.admin_profile.is_active