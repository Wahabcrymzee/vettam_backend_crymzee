import re
from datetime import timedelta
from hmac import compare_digest

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from api.companies.models import Company, CompanyBankDetail
from api.core.otp_helper import OTPtypes, get_random_otp
from api.core.sendmail import send_confirmation_code
from api.core.utils import DotsValidationError
from api.core.validators import (
    PasswordValidator,
    validate_nin,
    validate_profile_picture,
    validate_registration_number,
)
from api.employees.models import EmployeeProfile
from api.employees.services import account_lifecycle
from api.jwtauth.models import OTP
from api.users.validators import validate_international_mobile

User = get_user_model()


# ---------------------------------------------------------------------------
# JWT Tokens
# ---------------------------------------------------------------------------

class ReturnJWTTokensSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


# ---------------------------------------------------------------------------
# OTP
# ---------------------------------------------------------------------------

class OTPSerializer(serializers.Serializer):
    identifier = serializers.EmailField(write_only=True, required=True)
    otp_type = serializers.ChoiceField(OTPtypes.choices(), write_only=True)
    role = serializers.ChoiceField(User.Role.choices)

    def validate(self, attrs):
        identifier = attrs["identifier"]
        otp_type = attrs["otp_type"]
        role = attrs["role"]

        if otp_type == OTPtypes.FORGOT_PASSWORD.value:
            if not User.objects.active_identity().filter(email=identifier, role=role).exists():
                raise DotsValidationError({"user": ["User with this email does not exist."]})
        
        if otp_type == OTPtypes.CREATE_USER.value:
             if User.objects.active_identity().filter(email=identifier, role=role).exists():
                raise DotsValidationError({"user": ["User with this email already exists."]})

        otp_time_limit = timezone.now() - timedelta(minutes=1)
        existing_otp = OTP.objects.filter(
            identifier=identifier, type=otp_type, role=role, used=False
        ).order_by("-created_at").first()

        if existing_otp and OTP.objects.filter(
            identifier=identifier,
            type=otp_type,
            role=role,
            timeout__gt=timezone.now(),
            created_at__gte=otp_time_limit,
        ).exists():
            remaining = (existing_otp.created_at + timedelta(minutes=1) - timezone.now()).total_seconds()
            raise DotsValidationError(
                {"otp": [f"OTP already sent. Try again in {int(remaining)} seconds."]}
            )

        return attrs

    def create(self, validated_data):
        identifier = validated_data["identifier"]
        otp_type = validated_data["otp_type"]
        role = validated_data["role"]

        timeout = timezone.now() + timedelta(seconds=300)
        new_otp = OTP.objects.create(
            code=get_random_otp(),
            identifier=identifier,
            type=otp_type,
            timeout=timeout,
            role=role,
        )
        send_confirmation_code(new_otp)
        return validated_data


class VerifyOTPSerializer(serializers.Serializer):
    identifier = serializers.EmailField(write_only=True)
    otp_type = serializers.ChoiceField(OTPtypes.choices(), write_only=True)
    otp_code = serializers.CharField(write_only=True)
    role = serializers.ChoiceField(User.Role.choices)

    def validate(self, attrs):
        identifier = attrs["identifier"]
        otp_code = attrs["otp_code"]
        otp_type = attrs["otp_type"]
        role = attrs["role"]

        user_otp = (
            OTP.objects.filter(identifier=identifier, type=otp_type, role=role)
            .order_by("-pk")
            .first()
        )

        if not user_otp:
            raise DotsValidationError({"otp_code": ["Record not found."]})

        if user_otp.code != otp_code:
            raise DotsValidationError({"otp_code": ["Incorrect OTP."]})

        if user_otp.used:
            raise DotsValidationError({"otp_code": ["OTP has already been used."]})

        if timezone.now() > user_otp.timeout:
            raise DotsValidationError({"otp_code": ["OTP has expired. Please request a new one."]})

        user_otp.used = True
        user_otp.timeout = timezone.now() + timedelta(seconds=300)
        user_otp.save()
        return attrs


# ---------------------------------------------------------------------------
# Employee Registration
# ---------------------------------------------------------------------------

class EmployeeRegistrationSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(
        required=True,
        error_messages={"required": "First name is required.", "blank": "First name is required."},
    )
    last_name = serializers.CharField(
        required=True,
        error_messages={"required": "Last name is required.", "blank": "Last name is required."},
    )
    profile_picture = serializers.ImageField(
        required=True,
        validators=[validate_profile_picture],
        error_messages={"required": "Profile picture is required.", "empty": "Profile picture is required."},
    )
    email = serializers.EmailField(
        required=True,
        error_messages={
            "required": "Email is required.",
            "blank": "Email is required.",
            "invalid": "Please enter a valid email address.",
        },
    )
    phone_number = serializers.CharField(
        required=True,
        validators=[validate_international_mobile],
        error_messages={"required": "Phone number is required.", "blank": "Phone number is required."},
    )
    nin_number = serializers.CharField(
        required=True,
        validators=[validate_nin],
        error_messages={"required": "NIN is required.", "blank": "NIN is required."},
    )
    date_of_birth = serializers.DateField(
        required=True,
        input_formats=["%m/%d/%Y"],
        error_messages={
            "required": "Date of birth is required.",
            "invalid": "Please enter a valid date.",
        },
    )
    designation = serializers.CharField(
        required=True,
        error_messages={"required": "Designation is required.", "blank": "Designation is required."},
    )
    industry = serializers.CharField(
        required=True,
        error_messages={"required": "Industry is required.", "blank": "Industry is required."},
    )
    verification_token = serializers.CharField(write_only=True, required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
        validators=[
            PasswordValidator.supported_chars,
            PasswordValidator.one_symbol,
            PasswordValidator.lower_letter,
            PasswordValidator.upper_letter,
            PasswordValidator.number,
            PasswordValidator.length,
        ],
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Please confirm your password.", "blank": "Please confirm your password."},
    )

    class Meta:
        model = EmployeeProfile
        fields = (
            "first_name",
            "last_name",
            "profile_picture",
            "email",
            "phone_number",
            "nin_number",
            "date_of_birth",
            "designation",
            "industry",
            "verification_token",
            "password",
            "confirm_password",
        )

    def validate_first_name(self, value):
        if not re.match(r"^[A-Za-z\s\-']+$", value):
            raise serializers.ValidationError("First name can only contain letters.")
        return value

    def validate_last_name(self, value):
        if not re.match(r"^[A-Za-z\s\-']+$", value):
            raise serializers.ValidationError("Last name can only contain letters.")
        return value

    def validate(self, attrs):
        email = attrs["email"]
        verification_token = attrs["verification_token"]

        otp = (
            OTP.objects.filter(
                verification_token=verification_token,
                identifier=email,
                type=OTPtypes.CREATE_USER.value,
                role=User.Role.EMPLOYEE,
                token_used=False,
            )
            .order_by("-pk")
            .first()
        )
        if not otp:
            raise DotsValidationError({"verification_token": ["Invalid or expired verification token."]})
        if timezone.now() > otp.timeout:
            raise DotsValidationError({"verification_token": ["Verification token has expired. Please verify OTP again."]})

        if not compare_digest(attrs["password"], attrs["confirm_password"]):
            raise DotsValidationError({"confirm_password": ["Passwords do not match."]})
        # Accounts closed by their owner don't reserve their email / phone.
        identities = User.objects.active_identity()
        if identities.filter(email=email, role=User.Role.EMPLOYEE).exists():
            raise DotsValidationError({"email": ["This email is already registered."]})
        phone_number = attrs["phone_number"]
        if identities.filter(phone_number=phone_number, role=User.Role.EMPLOYEE).exists():
            raise DotsValidationError({"phone_number": ["This Phone number already exists."]})

        attrs["nin_number"] = account_lifecycle.normalize_nin(attrs["nin_number"])
        existing_profile = (
            EmployeeProfile.objects.select_related("user")
            .filter(nin_number=attrs["nin_number"])
            .first()
        )
        if existing_profile is not None:
            if not existing_profile.user.is_deleted:
                raise DotsValidationError({"nin_number": ["This NIN already exists. Please enter a unique NIN number."]})
            # NIN of a closed account: the view turns this into a rejoin request.
            attrs["_rejoin_profile"] = existing_profile

        attrs["_otp"] = otp
        return attrs

    def create(self, validated_data):
        otp = validated_data.pop("_otp")
        password = validated_data.pop("password")
        validated_data.pop("confirm_password")
        validated_data.pop("verification_token")
        email = validated_data.pop("email")
        phone_number = validated_data.pop("phone_number")

        user = User.objects.create(
            email=email,
            phone_number=phone_number,
            role=User.Role.EMPLOYEE,
            username=User.generate_username(email, User.Role.EMPLOYEE),
            is_verified=True,
        )
        user.set_password(password)
        user.save()

        otp.token_used = True
        otp.save(update_fields=["token_used"])

        employee_profile = EmployeeProfile.objects.create(user=user, **validated_data)
        return employee_profile


class ReturnEmployeeRegistrationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    has_bank_details = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeProfile
        fields = ("id", "first_name", "last_name", "nin_number", "email", "phone_number", "has_bank_details")

    def get_has_bank_details(self, obj):
        return hasattr(obj, "bank_detail") and obj.bank_detail is not None


# ---------------------------------------------------------------------------
# Employer / Company Registration
# ---------------------------------------------------------------------------

class ValidateEmployerBusinessEmailSerializer(serializers.Serializer):
    business_email = serializers.EmailField()

    def validate_business_email(self, value):
        if Company.objects.filter(business_email__iexact=value).exists():
            raise DotsValidationError(
                {"business_email": ["Company with this business email already exists."]}
            )
        if User.objects.filter(email__iexact=value, role=User.Role.EMPLOYER).exists():
            raise DotsValidationError(
                {"business_email": ["Company with this business email already exists."]}
            )
        return value


class EmployerRegistrationSerializer(serializers.ModelSerializer):
    registration_number = serializers.CharField(
        required=True,
        validators=[validate_registration_number],
        error_messages={
            "required": "Registration number is required.",
            "blank": "Registration number is required.",
        },
    )
    verification_token = serializers.CharField(write_only=True, required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
        validators=[
            PasswordValidator.supported_chars,
            PasswordValidator.one_symbol,
            PasswordValidator.lower_letter,
            PasswordValidator.upper_letter,
            PasswordValidator.number,
            PasswordValidator.length,
        ],
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Please confirm your password.", "blank": "Please confirm your password."},
    )
    agree_terms = serializers.BooleanField(write_only=True, required=True)
    bank_name = serializers.CharField(required=True, write_only=True)
    account_number = serializers.CharField(required=True, write_only=True)
    account_type = serializers.ChoiceField(
        choices=CompanyBankDetail.AccountType.choices, required=True, write_only=True
    )

    class Meta:
        model = Company
        fields = (
            "company_name",
            "registration_number",
            "business_email",
            "phone_number",
            "address",
            "city",
            "state",
            "country",
            "verification_token",
            "password",
            "confirm_password",
            "agree_terms",
            "bank_name",
            "account_number",
            "account_type",
        )

    def validate(self, attrs):
        business_email = attrs["business_email"]
        verification_token = attrs["verification_token"]

        otp = (
            OTP.objects.filter(
                verification_token=verification_token,
                identifier=business_email,
                type=OTPtypes.CREATE_USER.value,
                role=User.Role.EMPLOYER,
                token_used=False,
            )
            .order_by("-pk")
            .first()
        )
        if not otp:
            raise DotsValidationError({"verification_token": ["Invalid or expired verification token."]})
        if timezone.now() > otp.timeout:
            raise DotsValidationError({"verification_token": ["Verification token has expired. Please verify OTP again."]})

        if not attrs.get("agree_terms"):
            raise DotsValidationError({"agree_terms": ["You must agree to the terms and conditions."]})
        if not compare_digest(attrs["password"], attrs["confirm_password"]):
            raise DotsValidationError({"confirm_password": ["Passwords do not match."]})
        if User.objects.filter(email=business_email, role=User.Role.EMPLOYER).exists():
            raise DotsValidationError({"business_email": ["Employer with this email already exists."]})
        if Company.objects.filter(registration_number=attrs["registration_number"]).exists():
            raise DotsValidationError({"registration_number": ["Company with this registration number already exists."]})
        if Company.objects.filter(business_email=business_email).exists():
            raise DotsValidationError({"business_email": ["Company with this business email already exists."]})

        attrs["_otp"] = otp
        return attrs

    def create(self, validated_data):
        otp = validated_data.pop("_otp")
        password = validated_data.pop("password")
        validated_data.pop("confirm_password")
        validated_data.pop("agree_terms")
        validated_data.pop("verification_token")
        bank_name = validated_data.pop("bank_name")
        account_number = validated_data.pop("account_number")
        account_type = validated_data.pop("account_type")

        business_email = validated_data["business_email"]
        user = User.objects.create(
            email=business_email,
            phone_number=validated_data.get("phone_number"),
            role=User.Role.EMPLOYER,
            username=User.generate_username(business_email, User.Role.EMPLOYER),
            is_verified=True,
        )
        user.set_password(password)
        user.save()

        otp.token_used = True
        otp.save(update_fields=["token_used"])

        company = Company.objects.create(owner_user=user, **validated_data)
        CompanyBankDetail.objects.create(
            company=company,
            bank_name=bank_name,
            account_name=company.company_name,
            account_number=account_number,
            account_type=account_type,
        )

        return company


class ReturnEmployerRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ("id", "company_name", "registration_number", "business_email")


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

class ReturnUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "phone_number", "is_verified"]


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    email = serializers.EmailField(
        required=True,
        error_messages={
            "required": "Email is required.",
            "blank": "Email is required.",
            "invalid": "Please enter a valid email address.",
        },
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Parent TokenObtainPairSerializer.__init__ replaces the password field
        # with its own PasswordField, wiping our error_messages. Patch them back.
        self.fields["password"].error_messages["blank"] = "Password is required."
        self.fields["password"].error_messages["required"] = "Password is required."

    def to_internal_value(self, data):
        data_copy = data.copy()
        email = data.get("email", "")
        role = data.get("role", "")
        data_copy["username"] = User.generate_username(email, role)
        return super().to_internal_value(data_copy)


class BaseLoginSerializer(CustomTokenObtainPairSerializer):
    role = serializers.ChoiceField(choices=User.Role.choices)

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["user_id"] = user.id
        token["role"] = User.Role.ADMIN if user.is_superuser else user.role
        return token

    def validate(self, attrs):
        email = attrs.get("email", "")
        role = attrs.get("role", "")
        username = User.generate_username(email, role)
        user_obj = User.objects.filter(username=username).first()
        if user_obj and not user_obj.is_active:
            raise DotsValidationError({"credentials": ["Your account is inactive. Please contact support."]})
        try:
            validate_attrs = super().validate(attrs)
        except Exception:
            raise DotsValidationError({"credentials": ["No active account found with the given credentials."]})

        self.user.last_login = timezone.now()
        self.user.updated_at = timezone.now()
        self.user.save(update_fields=["last_login", "updated_at"])

        validate_attrs["user"] = ReturnUserSerializer(self.user).data
        validate_attrs["role"] = self.user.role
        return validate_attrs


class EmployeeLoginSerializer(BaseLoginSerializer):
    class Meta:
        ref_name = "Employee_Login"

    def validate(self, attrs):
        try:
            validate_attrs = super().validate(attrs)
        except DotsValidationError:
            rejoin_error = account_lifecycle.get_rejoin_login_error(
                attrs.get("email", ""), attrs.get("password", "")
            )
            if rejoin_error is not None:
                raise rejoin_error
            raise
        if self.user.role != User.Role.EMPLOYEE:
            raise DotsValidationError({"credentials": ["Invalid employee credentials."]})
        profile = getattr(self.user, "employee_profile", None)
        validate_attrs["user"]["full_name"] = profile.full_name if profile else None
        validate_attrs["user"]["has_bank_details"] = (
            hasattr(profile, "bank_detail") and profile.bank_detail is not None
        ) if profile else False
        return validate_attrs


class EmployerLoginSerializer(BaseLoginSerializer):
    class Meta:
        ref_name = "Employer_Login"

    def validate(self, attrs):
        validate_attrs = super().validate(attrs)
        if self.user.role != User.Role.EMPLOYER:
            raise DotsValidationError({"credentials": ["Invalid employer credentials."]})
        return validate_attrs


class AdminLoginSerializer(serializers.Serializer):
    """Admin login - only requires email and password, role is auto-determined"""
    email = serializers.EmailField(
        required=True,
        error_messages={"required": "Email is required.", "blank": "Email is required."},
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
    )

    def validate(self, attrs):
        """Validate credentials without requiring role parameter"""
        email = attrs.get("email", "").lower()
        password = attrs.get("password", "")
        
        # Find user by email and admin role
        user = User.objects.filter(email=email, role=User.Role.ADMIN).first()
        
        if not user:
            raise DotsValidationError({"credentials": ["Invalid admin credentials."]})
        
        if not user.is_active:
            raise DotsValidationError({"credentials": ["Your account is inactive. Please contact support."]})
        
        if not user.check_password(password):
            raise DotsValidationError({"credentials": ["Invalid admin credentials."]})
        
        # Update last login
        user.last_login = timezone.now()
        user.updated_at = timezone.now()
        user.save(update_fields=["last_login", "updated_at"])
        
        # Generate tokens
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(user)
        refresh["role"] = user.role
        
        attrs["access"] = str(refresh.access_token)
        attrs["refresh"] = str(refresh)
        attrs["user"] = ReturnUserSerializer(user).data
        # attrs["role"] = user.role
        
        return attrs


# ---------------------------------------------------------------------------
# Password
# ---------------------------------------------------------------------------

class PasswordResetSerializer(serializers.Serializer):
    class Meta:
        ref_name = "Password_Reset"

    verification_token = serializers.CharField(required=True, write_only=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
        validators=[
            PasswordValidator.supported_chars,
            PasswordValidator.one_symbol,
            PasswordValidator.lower_letter,
            PasswordValidator.upper_letter,
            PasswordValidator.number,
            PasswordValidator.length,
        ],
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Please confirm your password.", "blank": "Please confirm your password."},
    )

    def validate(self, data):
        if not compare_digest(data["password"], data["confirm_password"]):
            raise DotsValidationError({"confirm_password": ["Passwords do not match."]})
        return data


class UpdatePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, required=True)
    password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Password is required.", "blank": "Password is required."},
        validators=[
            PasswordValidator.supported_chars,
            PasswordValidator.one_symbol,
            PasswordValidator.lower_letter,
            PasswordValidator.upper_letter,
            PasswordValidator.number,
            PasswordValidator.length,
        ],
    )
    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        error_messages={"required": "Please confirm your password.", "blank": "Please confirm your password."},
    )

    def validate(self, data):
        user = self.context["request"].user
        if not user.check_password(data["old_password"]):
            raise DotsValidationError({"old_password": ["Old password is incorrect."]})
        if compare_digest(data["old_password"], data["password"]):
            raise DotsValidationError({"password": ["The new password cannot be the same as the current password."]})
        if not compare_digest(data["password"], data["confirm_password"]):
            raise DotsValidationError({"confirm_password": ["Passwords do not match."]})
        user.set_password(data["password"])
        user.save()
        return data
