from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from api.core.utils import DotsValidationError
from api.admins.models import AdminProfile, AdminInvitation

User = get_user_model()


class AdminInvitationListSerializer(serializers.ModelSerializer):
    """
    Serializer for listing admin invitations.
    Used in GET /api/admin/invitations/
    """
    admin_role_display = serializers.CharField(source="get_admin_role_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    invited_by_name = serializers.SerializerMethodField()
    invited_by_email = serializers.EmailField(source="invited_by.email", read_only=True)
    is_expired = serializers.SerializerMethodField()
    days_until_expiry = serializers.SerializerMethodField()

    class Meta:
        model = AdminInvitation
        fields = [
            "id",
            "email",
            "admin_role",
            "admin_role_display", 
            "invited_admin_name",
            "status",
            "status_display",
            "invited_by_name",
            "invited_by_email",
            "expires_at",
            "is_expired",
            "days_until_expiry",
            "created_at",
            "accepted_at",
        ]

    def get_invited_by_name(self, obj):
        """Get name of the admin who sent the invitation"""
        if hasattr(obj.invited_by, "admin_profile"):
            return obj.invited_by.admin_profile.full_name
        return obj.invited_by.email

    def get_is_expired(self, obj):
        """Check if invitation is expired"""
        return obj.is_expired()

    def get_days_until_expiry(self, obj):
        """Calculate days until invitation expires"""
        from django.utils import timezone
        if obj.is_expired():
            return 0
        delta = obj.expires_at - timezone.now()
        return max(0, delta.days)


class CreateAdminInvitationSerializer(serializers.ModelSerializer):
    """
    Serializer for creating admin invitations.
    Used in POST /api/admin/invitations/
    """
    class Meta:
        model = AdminInvitation
        fields = [
            "email",
            "admin_role", 
            "invited_admin_name",
        ]

    def validate_email(self, value):
        """Validate that email is not already in use"""
        # Check if user already exists with this email
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        
        # Check if there's already a pending invitation for this email
        if AdminInvitation.objects.filter(
            email__iexact=value, 
            status=AdminInvitation.Status.PENDING
        ).exists():
            raise serializers.ValidationError(
                "A pending invitation already exists for this email."
            )
        
        return value.lower()

    def validate_admin_role(self, value):
        """Validate that current admin can invite this role"""
        request = self.context.get("request")
        if not request or not hasattr(request.user, "admin_profile"):
            raise serializers.ValidationError("Invalid admin user.")
        
        current_admin = request.user.admin_profile
        
        if not current_admin.can_invite_role(value):
            if current_admin.admin_role == AdminProfile.AdminRole.ADMIN:
                raise serializers.ValidationError(
                    "Admin users can only invite Admin and Dispute Manager roles."
                )
            else:
                raise serializers.ValidationError(
                    "You don't have permission to invite this role."
                )

        # Only one admin per role is allowed at a time (Super Admin, Admin, Dispute Manager)
        role_label = AdminProfile.AdminRole(value).label

        if AdminProfile.objects.filter(admin_role=value, is_active=True).exists():
            raise serializers.ValidationError(
                f"A {role_label} already exists. Only one {role_label} is allowed at a time."
            )

        if AdminInvitation.objects.filter(
            admin_role=value, status=AdminInvitation.Status.PENDING
        ).exists():
            raise serializers.ValidationError(
                f"A pending invitation for {role_label} already exists. "
                "Please wait for it to be accepted or cancel it before sending a new one."
            )

        return value

    def create(self, validated_data):
        """Create admin invitation"""
        request = self.context["request"]
        validated_data["invited_by"] = request.user
        return super().create(validated_data)


class AcceptInvitationSerializer(serializers.Serializer):
    """
    Serializer for accepting admin invitations.
    Used in POST /api/admin/invitations/<token>/accept/
    """
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        help_text="Password for the new admin account"
    )
    confirm_password = serializers.CharField(
        write_only=True,
        help_text="Confirm password"
    )

    def validate(self, attrs):
        """Validate password confirmation"""
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({
                "confirm_password": ["Passwords do not match."]
            })
        return attrs

    def create(self, validated_data):
        """Accept invitation and create admin user"""
        invitation = self.context["invitation"]
        password = validated_data["password"]

        with transaction.atomic():
            # Create User
            user = User.objects.create(
                email=invitation.email,
                role=User.Role.ADMIN,
                username=User.generate_username(invitation.email, User.Role.ADMIN),
                is_verified=True,
                is_active=True,
            )
            user.set_password(password)
            user.save()

            # Create AdminProfile
            admin_profile = AdminProfile.objects.create(
                user=user,
                admin_role=invitation.admin_role,
                first_name=invitation.invited_admin_name.split()[0] if invitation.invited_admin_name.split() else "",
                last_name=" ".join(invitation.invited_admin_name.split()[1:]) if len(invitation.invited_admin_name.split()) > 1 else "",
                created_by=invitation.invited_by,
                is_active=True,
            )

            # Mark invitation as accepted
            invitation.status = AdminInvitation.Status.ACCEPTED
            invitation.accepted_by = user
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=["status", "accepted_by", "accepted_at"])

            return admin_profile


class AdminStaffListSerializer(serializers.ModelSerializer):
    """
    Serializer for listing admin staff.
    Used in GET /api/admin/staff/
    """
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    admin_role_display = serializers.CharField(source="get_admin_role_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)

    class Meta:
        model = AdminProfile
        fields = [
            "id",
            "user_id",
            "email",
            "username", 
            "admin_role",
            "admin_role_display",
            "first_name",
            "last_name",
            "full_name",
            "is_active",
            "last_login_at",
            "created_at",
            "created_by_name",
            "created_by_email",
        ]

    def get_created_by_name(self, obj):
        """Get name of admin who created this profile"""
        if not obj.created_by:
            return "System Bootstrap"
        
        if hasattr(obj.created_by, "admin_profile"):
            return obj.created_by.admin_profile.full_name
        return obj.created_by.email