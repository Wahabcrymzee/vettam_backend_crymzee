from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenViewBase

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.otp_helper import OTPtypes
from api.core.utils import verify_otp, DotsValidationError
from api.employees.services import account_lifecycle
from api.jwtauth.models import OTP
from api.jwtauth.serializer import (
    AdminLoginSerializer,
    EmployeeLoginSerializer,
    EmployeeRegistrationSerializer,
    EmployerLoginSerializer,
    EmployerRegistrationSerializer,
    ValidateEmployerBusinessEmailSerializer,
    OTPSerializer,
    PasswordResetSerializer,
    ReturnEmployeeRegistrationSerializer,
    ReturnEmployerRegistrationSerializer,
    ReturnJWTTokensSerializer,
    UpdatePasswordSerializer,
    VerifyOTPSerializer,
)

User = get_user_model()


class OTPViewSet(GenericDotsViewSet):
    serializer_class = OTPSerializer
    queryset = OTP.objects.all()
    permission_classes = [AllowAny]

    @action(
        detail=False,
        methods=["POST"],
        url_path="send",
        serializer_class=OTPSerializer,
    )
    def generate_otp(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.check_throttles(request)
        serializer.save()
        return helper.SuccessResponse("OTP sent successfully.")

    @action(
        detail=False,
        methods=["PATCH"],
        url_path="verify",
        serializer_class=VerifyOTPSerializer,
    )
    def verify_otp(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        identifier = serializer.validated_data["identifier"]
        otp_type = serializer.validated_data["otp_type"]
        role = serializer.validated_data["role"]

        user_otp = (
            OTP.objects.filter(identifier=identifier, type=otp_type, role=role)
            .order_by("-pk")
            .first()
        )
        return helper.SuccessResponse({"verification_token": user_otp.verification_token})


class EmployeeRegistrationViewSet(GenericDotsViewSet):
    serializer_class = ReturnEmployeeRegistrationSerializer
    serializer_create_class = EmployeeRegistrationSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)

        rejoin_profile = serializer.validated_data.get("_rejoin_profile")
        if rejoin_profile is not None:
            # The NIN belongs to a closed account: no login, an admin must approve.
            rejoin_request = account_lifecycle.submit_rejoin_request(
                profile=rejoin_profile,
                data=serializer.validated_data,
                otp=serializer.validated_data["_otp"],
            )
            return Response(
                {
                    "data": {
                        "status": "rejoin_pending",
                        "code": "rejoin_submitted",
                        "request_id": rejoin_request.id,
                        "message": (
                            "Your account was previously closed. We've sent a rejoin request to our team "
                            "for review. You'll receive an email at "
                            f"{account_lifecycle.mask_email(rejoin_request.email)} once it's reviewed."
                        ),
                    }
                },
                status=status.HTTP_202_ACCEPTED,
            )

        employee_profile = serializer.save()

        refresh = RefreshToken.for_user(employee_profile.user)
        refresh["role"] = employee_profile.user.role
        return Response(
            {
                "data": ReturnEmployeeRegistrationSerializer(employee_profile).data,
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class ValidateEmployerBusinessEmailViewSet(GenericDotsViewSet):
    serializer_class = ValidateEmployerBusinessEmailSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return helper.SuccessResponse(
            {"message": "Business email is available.", "business_email": serializer.validated_data["business_email"]}
        )


class EmployerRegistrationViewSet(GenericDotsViewSet):
    serializer_class = ReturnEmployerRegistrationSerializer
    serializer_create_class = EmployerRegistrationSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = serializer.save()

        refresh = RefreshToken.for_user(company.owner_user)
        refresh["role"] = company.owner_user.role
        return Response(
            {
                "data": ReturnEmployerRegistrationSerializer(company).data,
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class EmployeeLoginViewSet(TokenViewBase):
    serializer_class = EmployeeLoginSerializer
    permission_classes = [AllowAny]


class EmployerLoginViewSet(TokenViewBase):
    serializer_class = EmployerLoginSerializer
    permission_classes = [AllowAny]


class AdminLoginViewSet(TokenViewBase):
    serializer_class = AdminLoginSerializer
    permission_classes = [AllowAny]


class PasswordResetView(GenericDotsViewSet):
    serializer_class = PasswordResetSerializer
    permission_classes = [AllowAny]
    queryset = OTP.objects.all()

    @action(
        detail=False,
        methods=["PATCH"],
        url_path="reset",
        serializer_class=PasswordResetSerializer,
    )
    def reset_password(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        verification_token = serializer.validated_data["verification_token"]
        password = serializer.validated_data["password"]

        otp = OTP.objects.filter(verification_token=verification_token).order_by("-pk").first()
        if not otp:
            raise DotsValidationError({"verification_token": ["Invalid or expired token."]})

        verify_otp(token=verification_token, identifier=otp.identifier, otp_type=otp.type)

        user = User.objects.active_identity().filter(email=otp.identifier, role=otp.role).first()
        if not user:
            raise DotsValidationError({"user": ["User not found."]})

        user.set_password(password)
        user.save()
        otp.token_used = True
        otp.save()
        return helper.SuccessResponse({"message": "Password reset successfully."})

    @action(
        detail=False,
        methods=["PATCH"],
        url_path="change",
        serializer_class=UpdatePasswordSerializer,
        permission_classes=[IsAuthenticated],
    )
    def change_password(self, request, *args, **kwargs):
        serializer = UpdatePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return helper.SuccessResponse({"message": "Password changed successfully."})


class UserLogout(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh", None)
        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."}, status=status.HTTP_400_BAD_REQUEST
            )
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response(status=status.HTTP_205_RESET_CONTENT)
        except Exception as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
