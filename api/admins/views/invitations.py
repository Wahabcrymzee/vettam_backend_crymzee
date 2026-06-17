from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import AllowAny

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.utils import DotsValidationError
from api.admins.models import AdminProfile, AdminInvitation
from api.admins.permissions import IsAdminUser, CanInviteAdmins, IsSuperAdmin
from api.admins.serializers.invitations import (
    AdminInvitationListSerializer,
    CreateAdminInvitationSerializer,
    AcceptInvitationSerializer,
    AdminStaffListSerializer,
)
from api.admins.services import send_admin_invitation_email
from api.admins.models import AdminActivityLog
from api.admins.activity import log_activity


class AdminInvitationViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Admin Invitation management.
    
    GET /api/admin/invitations/ - List all invitations
    POST /api/admin/invitations/ - Send new invitation
    DELETE /api/admin/invitations/<id>/ - Cancel invitation
    POST /api/admin/invitations/<id>/resend/ - Resend invitation
    """
    serializer_class = AdminInvitationListSerializer
    serializer_create_class = CreateAdminInvitationSerializer
    permission_classes = [IsAdminUser, CanInviteAdmins]

    def get_queryset(self):
        """Return invitations based on admin role permissions"""
        user = self.request.user
        admin_profile = user.admin_profile

        # Super Admin can see all invitations
        if admin_profile.admin_role == AdminProfile.AdminRole.SUPER_ADMIN:
            return AdminInvitation.objects.select_related("invited_by", "invited_by__admin_profile").order_by("-created_at")
        
        # Admin can see invitations they sent and invitations for roles they can invite
        elif admin_profile.admin_role == AdminProfile.AdminRole.ADMIN:
            return AdminInvitation.objects.filter(
                invited_by=user
            ).select_related("invited_by", "invited_by__admin_profile").order_by("-created_at")
        
        # Dispute Manager cannot access invitations
        else:
            return AdminInvitation.objects.none()

    def list(self, request, *args, **kwargs):
        """List invitations with filters"""
        queryset = self.filter_queryset(self.get_queryset())
        
        # Optional filters
        status = request.query_params.get("status")
        if status:
            queryset = queryset.filter(status=status)
        
        admin_role = request.query_params.get("admin_role")
        if admin_role:
            queryset = queryset.filter(admin_role=admin_role)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))
        
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    def create(self, request, *args, **kwargs):
        """Send admin invitation"""
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = serializer.save()

        # Send invitation email
        email_sent = send_admin_invitation_email(invitation)
        if not email_sent:
            pass

        log_activity(
            request.user,
            AdminActivityLog.Action.STAFF_INVITED,
            f"Sent invitation to '{invitation.email}' for role '{invitation.admin_role}'",
            request=request,
            metadata={"invitation_id": invitation.id, "email": invitation.email, "role": invitation.admin_role},
        )

        return helper.SuccessResponse(
            {
                "message": "Admin invitation sent successfully.",
                "invitation": AdminInvitationListSerializer(invitation).data,
            }
        )

    def destroy(self, request, pk=None):
        """Cancel/delete invitation (Super Admin only)"""
        if request.user.admin_profile.admin_role != AdminProfile.AdminRole.SUPER_ADMIN:
            raise DotsValidationError(
                {"permission": ["Only Super Admin can delete invitations."]}
            )
        
        invitation = get_object_or_404(AdminInvitation, pk=pk)
        
        if invitation.status != AdminInvitation.Status.PENDING:
            raise DotsValidationError(
                {"invitation": ["Only pending invitations can be cancelled."]}
            )
        
        invitation.status = AdminInvitation.Status.CANCELLED
        invitation.save(update_fields=["status"])

        log_activity(
            request.user,
            AdminActivityLog.Action.INVITATION_CANCELLED,
            f"Cancelled invitation for '{invitation.email}'",
            request=request,
            metadata={"invitation_id": invitation.id, "email": invitation.email},
        )

        return helper.SuccessResponse(
            {"message": "Invitation cancelled successfully."}
        )

    @action(detail=True, methods=["POST"])
    def resend(self, request, pk=None):
        """Resend invitation email"""
        invitation = get_object_or_404(AdminInvitation, pk=pk)
        
        # Check if current user can resend this invitation
        current_admin = request.user.admin_profile
        if (current_admin.admin_role != AdminProfile.AdminRole.SUPER_ADMIN and 
            invitation.invited_by != request.user):
            raise DotsValidationError(
                {"permission": ["You can only resend invitations you sent."]}
            )
        
        if invitation.status != AdminInvitation.Status.PENDING:
            raise DotsValidationError(
                {"invitation": ["Only pending invitations can be resent."]}
            )
        
        if invitation.is_expired():
            raise DotsValidationError(
                {"invitation": ["Cannot resend expired invitation. Please create a new one."]}
            )
        
        # Resend invitation email
        email_sent = send_admin_invitation_email(invitation)
        if not email_sent:
            # Log warning but don't fail the resend
            pass
        
        return helper.SuccessResponse(
            {"message": "Invitation resent successfully."}
        )



class AcceptInvitationViewSet(GenericDotsViewSet):
    """
    Public endpoint for accepting admin invitations.
    
    POST /api/admin/invitations/<token>/accept/
    """
    serializer_class = AcceptInvitationSerializer
    permission_classes = [AllowAny]  # Public endpoint

    def create(self, request, token=None):
        """Accept admin invitation"""
        invitation = get_object_or_404(AdminInvitation, token=token)
        
        # Validate invitation
        if not invitation.is_valid():
            if invitation.is_expired():
                raise DotsValidationError(
                    {"invitation": ["This invitation has expired."]}
                )
            else:
                raise DotsValidationError(
                    {"invitation": ["This invitation is no longer valid."]}
                )
        
        serializer = self.get_serializer(
            data=request.data,
            context={"invitation": invitation}
        )
        serializer.is_valid(raise_exception=True)
        admin_profile = serializer.save()

        return helper.SuccessResponse(
            {
                "message": "Admin account created successfully.",
                "admin_profile": {
                    "id": admin_profile.id,
                    "email": admin_profile.user.email,
                    "admin_role": admin_profile.admin_role,
                    "full_name": admin_profile.full_name,
                }
            }
        )


class AdminStaffViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Admin Staff management.
    
    GET /api/admin/staff/ - List all admin users
    PATCH /api/admin/staff/<id>/deactivate/ - Deactivate admin (Super Admin only)
    """
    serializer_class = AdminStaffListSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        """Return admin staff based on permissions"""
        # All admin types can see the staff list
        return AdminProfile.objects.select_related(
            "user", "created_by", "created_by__admin_profile"
        ).order_by("-created_at")

    def list(self, request, *args, **kwargs):
        """List admin staff with filters"""
        queryset = self.filter_queryset(self.get_queryset())
        
        # Optional filters
        admin_role = request.query_params.get("admin_role")
        if admin_role:
            queryset = queryset.filter(admin_role=admin_role)
        
        is_active = request.query_params.get("is_active")
        if is_active is not None:
            is_active_bool = is_active.lower() in ["true", "1", "yes"]
            queryset = queryset.filter(is_active=is_active_bool)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))
        
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    @action(detail=True, methods=["PATCH"], permission_classes=[IsAdminUser, IsSuperAdmin])
    def deactivate(self, request, pk=None):
        """Deactivate admin user (Super Admin only)"""
        admin_profile = get_object_or_404(AdminProfile, pk=pk)
        
        # Prevent deactivating self
        if admin_profile.user == request.user:
            raise DotsValidationError(
                {"admin": ["You cannot deactivate your own account."]}
            )
        
        # Prevent deactivating the last Super Admin
        if (admin_profile.admin_role == AdminProfile.AdminRole.SUPER_ADMIN and
            AdminProfile.objects.filter(
                admin_role=AdminProfile.AdminRole.SUPER_ADMIN,
                is_active=True
            ).count() <= 1):
            raise DotsValidationError(
                {"admin": ["Cannot deactivate the last active Super Admin."]}
            )
        
        admin_profile.is_active = False
        admin_profile.save(update_fields=["is_active"])

        # Also deactivate the user account
        admin_profile.user.is_active = False
        admin_profile.user.save(update_fields=["is_active"])

        log_activity(
            request.user,
            AdminActivityLog.Action.STAFF_DEACTIVATED,
            f"Deactivated admin '{admin_profile.full_name}' (Role: {admin_profile.admin_role})",
            request=request,
            metadata={"admin_profile_id": admin_profile.id},
        )

        return helper.SuccessResponse(
            {"message": f"Admin {admin_profile.full_name} has been deactivated."}
        )

    @action(detail=True, methods=["PATCH"], permission_classes=[IsAdminUser, IsSuperAdmin])
    def reactivate(self, request, pk=None):
        """Reactivate admin user (Super Admin only)"""
        admin_profile = get_object_or_404(AdminProfile, pk=pk)
        
        if admin_profile.is_active:
            raise DotsValidationError(
                {"admin": ["Admin is already active."]}
            )
        
        admin_profile.is_active = True
        admin_profile.save(update_fields=["is_active"])
        
        # Also reactivate the user account
        admin_profile.user.is_active = True
        admin_profile.user.save(update_fields=["is_active"])

        log_activity(
            request.user,
            AdminActivityLog.Action.STAFF_REACTIVATED,
            f"Reactivated admin '{admin_profile.full_name}' (Role: {admin_profile.admin_role})",
            request=request,
            metadata={"admin_profile_id": admin_profile.id},
        )

        return helper.SuccessResponse(
            {"message": f"Admin {admin_profile.full_name} has been reactivated."}
        )