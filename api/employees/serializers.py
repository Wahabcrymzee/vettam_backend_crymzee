from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Avg
from django.utils import timezone
from rest_framework import serializers

from api.core.otp_helper import OTPtypes
from api.core.utils import DotsValidationError
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.jwtauth.models import OTP
from api.employees.models import EmployeeBankDetail

User = get_user_model()


class EmployeeDashboardSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    profile_picture = serializers.ImageField(read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    latest_designation = serializers.SerializerMethodField()
    overall_rating = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeProfile
        fields = (
            "id",
            "full_name",
            "profile_picture",
            "email",
            "phone_number",
            "designation",
            "industry",
            "latest_designation",
            "overall_rating",
        )

    def get_latest_designation(self, obj):
        latest = (
            EmploymentRecord.objects.filter(employee=obj)
            .order_by("-start_date", "-id")
            .first()
        )
        if not latest:
            return None
        return latest.designation

    def get_overall_rating(self, obj):
        result = obj.reviews.filter(is_visible=True).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        if avg is None:
            return None
        return round(avg, 2)


class ChangeEmailRequestSerializer(serializers.Serializer):
    """Step 1 — sends OTP to the new email."""
    new_email = serializers.EmailField(required=True)

    def validate_new_email(self, value):
        request = self.context["request"]
        if User.objects.filter(email=value, role=request.user.role).exists():
            raise DotsValidationError({"new_email": ["The new email cannot be the same as the current email."]})
        return value


class ChangeEmailConfirmSerializer(serializers.Serializer):
    """Step 2 — verifies token and updates email."""
    new_email = serializers.EmailField(required=True)
    verification_token = serializers.CharField(required=True, write_only=True)

    def validate(self, attrs):
        new_email = attrs["new_email"]
        verification_token = attrs["verification_token"]
        request = self.context["request"]

        otp = (
            OTP.objects.filter(
                verification_token=verification_token,
                identifier=new_email,
                type=OTPtypes.CHANGE_EMAIL.value,
                role=request.user.role,
                token_used=False,
            )
            .order_by("-pk")
            .first()
        )
        if not otp:
            raise DotsValidationError({"verification_token": ["Invalid or expired verification token."]})
        if timezone.now() > otp.timeout:
            raise DotsValidationError({"verification_token": ["Verification token has expired. Please request a new OTP."]})

        if User.objects.filter(email=new_email, role=request.user.role).exists():
            raise DotsValidationError({"new_email": ["The new email cannot be the same as the current email."]})

        attrs["_otp"] = otp
        return attrs

    def save(self, **kwargs):
        request = self.context["request"]
        user = request.user
        otp = self.validated_data["_otp"]
        new_email = self.validated_data["new_email"]

        user.email = new_email
        user.username = User.generate_username(new_email, user.role)
        user.save(update_fields=["email", "username"])

        otp.token_used = True
        otp.save(update_fields=["token_used"])
        return user


class UpdatePhoneSerializer(serializers.Serializer):
    phone_number = serializers.CharField(required=True)

    def save(self, **kwargs):
        user = self.context["request"].user
        user.phone_number = self.validated_data["phone_number"]
        user.save(update_fields=["phone_number"])
        return user


class BankDetailSerializer(serializers.Serializer):
    """Read — includes NIN from EmployeeProfile."""
    nin_number = serializers.CharField(source="employee.nin_number", read_only=True)
    bank_name = serializers.CharField()
    account_name = serializers.CharField()
    account_number = serializers.CharField()
    account_type = serializers.ChoiceField(choices=EmployeeBankDetail.AccountType.choices)


class UpdateBankDetailSerializer(serializers.Serializer):
    bank_name = serializers.CharField(required=False)
    account_name = serializers.CharField(required=False)
    account_number = serializers.CharField(required=False)
    account_type = serializers.ChoiceField(
        choices=EmployeeBankDetail.AccountType.choices,
        required=False,
    )


    def save(self, **kwargs):
        employee = self.context["request"].user.employee_profile
        bank_detail, _ = EmployeeBankDetail.objects.get_or_create(
            employee=employee,
            defaults={
                "bank_name": "",
                "account_name": "",
                "account_number": ""
            },
        )
        for field, value in self.validated_data.items():
            setattr(bank_detail, field, value)
        bank_detail.save()
        return bank_detail
