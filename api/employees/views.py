from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin, UpdateDotsModelMixin
from api.core.otp_helper import OTPtypes, get_random_otp
from api.core.permission import IsEmployee
from api.core.sendmail import send_confirmation_code
from api.disputes.models import Dispute, DisputeMessage
from api.employees.serializers import (
    BankDetailSerializer,
    DeleteAccountSerializer,
    ChangeEmailConfirmSerializer,
    ChangeEmailRequestSerializer,
    EmployeeDashboardSerializer,
    EmployeeDisputeDetailSerializer,
    EmployeeDisputeListSerializer,
    EmployeeDisputeMessageSerializer,
    UpdateBankDetailSerializer,
    UpdatePhoneSerializer,
)
from api.employees.services import account_lifecycle
from api.jwtauth.models import OTP
from api.notifications.models import Notification
from api.notifications.services import notify_user



class EmployeeDashboardViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    serializer_class = EmployeeDashboardSerializer
    permission_classes = [IsEmployee]

    def get_object(self):
        return self.request.user.employee_profile
    
    @action(detail=False, methods=['patch'], permission_classes=[IsAuthenticated, IsEmployee])
    def update_history(self, request):
        """Update employee work history and notify employer"""
        employee = self.request.user.employee_profile
        
        # Get the fields being updated
        updated_fields = list(request.data.keys())
        
        # Update employee profile
        serializer = EmployeeDashboardSerializer(
            employee,
            data=request.data,
            partial=True,
            context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        # Create EMPLOYEE_HISTORY_UPDATED notification for employer
        try:
            employer_user = employee.company.owner_user
            
            notify_user(
                user=employer_user,
                title="Employee History Updated",
                body=f"{employee.full_name}'s work history has been updated.",
                notification_type=Notification.NotificationType.EMPLOYEE_HISTORY_UPDATED,
                ref_id=employee.id,
                data={
                    "employee_id": employee.id,
                    "employee_name": employee.full_name,
                    "updated_fields": updated_fields,
                    "updated_by": request.user.email,
                    "updated_date": timezone.now().isoformat(),
                },
            )
        except Exception:
            pass  # Silently fail if company or owner not found
        
        return helper.SuccessResponse(serializer.data)


class EmployeeContactViewSet(GenericDotsViewSet):
    permission_classes = [IsEmployee]
    serializer_class = EmployeeDashboardSerializer  # default, overridden per action

    @action(
        detail=False,
        methods=["POST"],
        url_path="email/request",
        serializer_class=ChangeEmailRequestSerializer,
    )
    def request_email_change(self, request, *args, **kwargs):
        """Send OTP to new email before changing it."""
        serializer = ChangeEmailRequestSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        new_email = serializer.validated_data["new_email"]


        otp = OTP.objects.create(
            code=get_random_otp(),
            identifier=new_email,
            type=OTPtypes.CHANGE_EMAIL.value,
            timeout=timezone.now() + timedelta(seconds=300),
            role=request.user.role,
        )
        send_confirmation_code(otp)
        return helper.SuccessResponse("OTP sent to new email address.")

    @action(
        detail=False,
        methods=["PATCH"],
        url_path="email/confirm",
        serializer_class=ChangeEmailConfirmSerializer,
    )
    def confirm_email_change(self, request, *args, **kwargs):
        """Verify OTP token and update email."""
        serializer = ChangeEmailConfirmSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return helper.SuccessResponse({"message": "Email updated successfully."})

    @action(
        detail=False,
        methods=["PATCH"],
        url_path="phone",
        serializer_class=UpdatePhoneSerializer,
    )
    def update_phone(self, request, *args, **kwargs):
        """Directly update phone number — no OTP required."""
        serializer = UpdatePhoneSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return helper.SuccessResponse({"message": "Phone number updated successfully."})


class BankDetailViewSet(RetrieveDotsModelMixin, UpdateDotsModelMixin, GenericDotsViewSet):
    permission_classes = [IsAuthenticated, IsEmployee]
    serializer_class = BankDetailSerializer
    serializer_create_class = UpdateBankDetailSerializer

    def get_object(self):
        employee = self.request.user.employee_profile
        return getattr(employee, "bank_detail", None)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance is None:
            return helper.SuccessResponse(None)
        return super().retrieve(request, *args, **kwargs)


class EmployeeDisputeViewSet(GenericDotsViewSet):
    """Employee-facing dispute endpoints — scoped to the authenticated employee."""
    permission_classes = [IsEmployee]

    def _get_employee_dispute(self, pk):
        employee = self.request.user.employee_profile
        return get_object_or_404(
            Dispute.objects.select_related("company", "review", "employment_record"),
            pk=pk,
            employee=employee,
        )

    def list(self, request, *args, **kwargs):
        employee = request.user.employee_profile
        queryset = (
            Dispute.objects.filter(employee=employee)
            .select_related("company")
            .order_by("-created_at")
        )

        status = request.query_params.get("status")
        if status:
            queryset = queryset.filter(status=status)

        dispute_type = request.query_params.get("dispute_type")
        if dispute_type:
            queryset = queryset.filter(dispute_type=dispute_type)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = EmployeeDisputeListSerializer(page, many=True, context={"request": request})
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))

        serializer = EmployeeDisputeListSerializer(queryset, many=True, context={"request": request})
        return helper.SuccessResponse({"data": serializer.data})

    def retrieve(self, request, pk=None, *args, **kwargs):
        dispute = self._get_employee_dispute(pk)
        serializer = EmployeeDisputeDetailSerializer(dispute, context={"request": request})
        return helper.SuccessResponse({"data": serializer.data})

    @action(detail=True, methods=["GET"], url_path="messages")
    def messages(self, request, pk=None):
        dispute = self._get_employee_dispute(pk)
        queryset = (
            DisputeMessage.objects.filter(
                dispute=dispute,
                recipient_type=DisputeMessage.RecipientType.EMPLOYEE,
            )
            .select_related("sender")
            .order_by("created_at")
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = EmployeeDisputeMessageSerializer(page, many=True, context={"request": request})
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))

        serializer = EmployeeDisputeMessageSerializer(queryset, many=True, context={"request": request})
        return helper.SuccessResponse({"data": serializer.data})



class EmployeeAccountDeletionViewSet(GenericDotsViewSet):
    """Employee self-service account closure (soft delete)."""
    permission_classes = [IsAuthenticated, IsEmployee]
    serializer_class = DeleteAccountSerializer

    def preview(self, request, *args, **kwargs):
        """What will happen if the employee closes their account."""
        return helper.SuccessResponse(account_lifecycle.get_deletion_preview(request.user))

    def delete_account(self, request, *args, **kwargs):
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account_lifecycle.delete_employee_account(
            user=request.user,
            password=serializer.validated_data["password"],
            reason=serializer.validated_data.get("reason"),
        )
        return helper.SuccessResponse({"message": "Your account has been closed."})
