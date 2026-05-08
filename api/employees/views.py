from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin, UpdateDotsModelMixin
from api.core.permission import IsEmployee
from api.employees.serializers import (
    BankDetailSerializer,
    ChangeEmailConfirmSerializer,
    ChangeEmailRequestSerializer,
    EmployeeDashboardSerializer,
    UpdateBankDetailSerializer,
    UpdatePhoneSerializer,
)
from datetime import timedelta
from django.utils import timezone
from api.core.otp_helper import OTPtypes, get_random_otp
from api.core.sendmail import send_confirmation_code
from api.jwtauth.models import OTP



class EmployeeDashboardViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    serializer_class = EmployeeDashboardSerializer
    permission_classes = [IsAuthenticated, IsEmployee]

    def get_object(self):
        return self.request.user.employee_profile


class EmployeeContactViewSet(GenericDotsViewSet):
    permission_classes = [IsAuthenticated, IsEmployee]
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

