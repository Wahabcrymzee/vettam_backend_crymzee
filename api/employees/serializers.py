from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Avg
from django.utils import timezone
from rest_framework import serializers

from api.core.otp_helper import OTPtypes
from api.core.utils import DotsValidationError
from api.employees.models import EmployeeProfile, EmployeeBankDetail
from api.employment.models import EmploymentRecord
from api.jwtauth.models import OTP
from api.disputes.models import Dispute, DisputeMessage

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
            "first_name",
            "last_name",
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
        if User.objects.active_identity().filter(email=value, role=request.user.role).exists():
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

        if User.objects.active_identity().filter(email=new_email, role=request.user.role).exists():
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


# ------------------------------------------------------------------ #
# Employee Dispute Serializers                                         #
# ------------------------------------------------------------------ #

class EmployeeDisputeListSerializer(serializers.ModelSerializer):
    """Dispute list as seen by the employee who raised it."""
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    dispute_type_display = serializers.CharField(source="get_dispute_type_display", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    messages_count = serializers.SerializerMethodField()
    is_urgent = serializers.SerializerMethodField()

    class Meta:
        model = Dispute
        fields = [
            "id",
            "title",
            "dispute_type",
            "dispute_type_display",
            "status",
            "status_display",
            "reason",
            "company_name",
            "messages_count",
            "is_urgent",
            "created_at",
            "updated_at",
        ]

    def get_messages_count(self, obj):
        return obj.messages.filter(
            recipient_type=DisputeMessage.RecipientType.EMPLOYEE
        ).count()

    def get_is_urgent(self, obj):
        return obj.status == Dispute.Status.URGENT


class EmployeeDisputeDetailSerializer(serializers.ModelSerializer):
    """Full dispute detail as seen by the employee."""
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    dispute_type_display = serializers.CharField(source="get_dispute_type_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    company_details = serializers.SerializerMethodField()
    review_details = serializers.SerializerMethodField()
    employment_record_details = serializers.SerializerMethodField()
    messages_count = serializers.SerializerMethodField()
    is_urgent = serializers.SerializerMethodField()

    class Meta:
        model = Dispute
        fields = [
            "id",
            "title",
            "dispute_type",
            "dispute_type_display",
            "status",
            "status_display",
            "priority",
            "priority_display",
            "reason",
            "final_decision",
            "company_details",
            "review_details",
            "employment_record_details",
            "messages_count",
            "is_urgent",
            "resolved_at",
            "created_at",
            "updated_at",
        ]

    def get_company_details(self, obj):
        company = obj.company
        return {
            "id": company.id,
            "company_name": company.company_name,
            "business_email": company.business_email,
        }

    def get_review_details(self, obj):
        if not obj.review:
            return None
        review = obj.review
        return {
            "id": review.id,
            "rating": review.rating,
            "feedback": review.feedback_text,
            "category": review.category,
            "submitted_at": review.created_at,
        }

    def get_employment_record_details(self, obj):
        if not obj.employment_record:
            return None
        record = obj.employment_record
        return {
            "id": record.id,
            "department": record.department,
            "designation": record.designation,
            "employment_type": record.get_employment_type_display(),
            "start_date": record.start_date,
            "end_date": record.end_date,
        }

    def get_messages_count(self, obj):
        return obj.messages.filter(
            recipient_type=DisputeMessage.RecipientType.EMPLOYEE
        ).count()

    def get_is_urgent(self, obj):
        return obj.status == Dispute.Status.URGENT


class EmployeeDisputeMessageSerializer(serializers.ModelSerializer):
    """A single message in the employee ↔ admin conversation."""
    sender_name = serializers.SerializerMethodField()
    sender_role = serializers.SerializerMethodField()
    attachment_url = serializers.SerializerMethodField()

    class Meta:
        model = DisputeMessage
        fields = [
            "id",
            "message",
            "attachment",
            "attachment_url",
            "sender_name",
            "sender_role",
            "created_at",
        ]

    def get_sender_name(self, obj):
        user = obj.sender
        if hasattr(user, "admin_profile"):
            return user.admin_profile.full_name
        if hasattr(user, "employee_profile"):
            return user.employee_profile.full_name
        return user.email

    def get_sender_role(self, obj):
        return obj.sender.role

    def get_attachment_url(self, obj):
        if obj.attachment:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.attachment.url)
            return obj.attachment.url
        return None


class DeleteAccountSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, required=True)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)
