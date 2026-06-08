from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.admins.models import AdminProfile

User = get_user_model()


class AdminMeSerializer(serializers.ModelSerializer):
    """
    Serializer for GET /api/admin/me/ endpoint.
    Returns admin profile with role and permissions.
    """
    # User fields
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    is_verified = serializers.BooleanField(source="user.is_verified", read_only=True)
    user_created_at = serializers.DateTimeField(source="user.created_at", read_only=True)
    
    # Admin profile fields
    admin_role_display = serializers.CharField(source="get_admin_role_display", read_only=True)
    permissions = serializers.SerializerMethodField()
    
    # Invitation info (who created this admin)
    created_by_name = serializers.SerializerMethodField()
    created_by_email = serializers.SerializerMethodField()

    class Meta:
        model = AdminProfile
        fields = [
            # User info
            "user_id",
            "email", 
            "username",
            "is_verified",
            "user_created_at",
            
            # Admin profile info
            "id",
            "admin_role",
            "admin_role_display", 
            "first_name",
            "last_name",
            "full_name",
            "is_active",
            "permissions",
            "last_login_at",
            "created_at",
            "updated_at",
            
            # Creation info
            "created_by_name",
            "created_by_email",
        ]

    def get_permissions(self, obj):
        """Return list of permissions for this admin role"""
        return obj.get_permissions()

    def get_created_by_name(self, obj):
        """Return name of admin who created this profile"""
        if not obj.created_by:
            return "System Bootstrap"  # For the first super admin
        
        if hasattr(obj.created_by, "admin_profile"):
            return obj.created_by.admin_profile.full_name
        return obj.created_by.email

    def get_created_by_email(self, obj):
        """Return email of admin who created this profile"""
        if not obj.created_by:
            return None
        return obj.created_by.email