import re
import secrets
import string

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Avg
from rest_framework import serializers

from api.core.utils import DotsValidationError
from api.core.validators import validate_nin, validate_profile_picture
from api.companies.models import Company, CompanyBankDetail
from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile, EmployeeBankDetail
from api.employees.services import account_lifecycle
from api.employers.models import EmployerActivity
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview
from api.users.validators import validate_international_mobile

User = get_user_model()


def _generate_secure_password() -> str:
    """
    Generate a 12-character random password that satisfies all PasswordValidator rules:
    uppercase, lowercase, digit, symbol, min-length 8.
    """
    symbols = "!@#$%^&*"
    alphabet = string.ascii_letters + string.digits + symbols
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(12))
        if (
            any(c.isupper() for c in pwd)
            and any(c.islower() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in symbols for c in pwd)
        ):
            return pwd


class EmployerAddEmployeeSerializer(serializers.Serializer):
    first_name = serializers.CharField(
        required=True,
        error_messages={"required": "First name is required.", "blank": "First name is required."},
    )
    last_name = serializers.CharField(
        required=True,
        error_messages={"required": "Last name is required.", "blank": "Last name is required."},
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
    date_of_birth = serializers.DateField(
        required=True,
        input_formats=["%m/%d/%Y"],
        error_messages={
            "required": "Date of birth is required.",
            "invalid": "Please enter a valid date.",
        },
    )
    nin_number = serializers.CharField(
        required=True,
        validators=[validate_nin],
        error_messages={"required": "NIN is required.", "blank": "NIN is required."},
    )
    designation = serializers.CharField(
        required=True,
        error_messages={"required": "Designation is required.", "blank": "Designation is required."},
    )
    industry = serializers.CharField(
        required=True,
        error_messages={"required": "Industry is required.", "blank": "Industry is required."},
    )
    profile_picture = serializers.ImageField(
        required=True,
        validators=[validate_profile_picture],
        error_messages={"required": "Profile picture is required.", "empty": "Profile picture is required."},
    )
    confirm_accuracy = serializers.BooleanField(
        required=True,
        error_messages={"required": "Please confirm the accuracy of the information provided."},
    )
    
    # Bank Details (Optional)
    bank_name = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional: Bank name for the employee's account"
    )
    account_name = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional: Account holder name"
    )
    account_number = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional: Bank account number"
    )
    account_type = serializers.ChoiceField(
        choices=EmployeeBankDetail.AccountType.choices,
        required=False,
        allow_null=True,
        help_text="Optional: Type of bank account (savings, domiciliary, current)"
    )

    def validate_first_name(self, value):
        if not re.match(r"^[A-Za-z\s\-']+$", value):
            raise serializers.ValidationError("First name can only contain letters.")
        return value

    def validate_last_name(self, value):
        if not re.match(r"^[A-Za-z\s\-']+$", value):
            raise serializers.ValidationError("Last name can only contain letters.")
        return value

    def validate_confirm_accuracy(self, value):
        if not value:
            raise serializers.ValidationError(
                "You must confirm that the information provided is accurate."
            )
        return value

    def validate(self, attrs):
        email = attrs["email"]
        phone_number = attrs["phone_number"]
        nin_number = attrs["nin_number"]

        identities = User.objects.active_identity()
        if identities.filter(email=email, role=User.Role.EMPLOYEE).exists():
            raise DotsValidationError({"email": ["An employee with this email already exists."]})
        if identities.filter(phone_number=phone_number, role=User.Role.EMPLOYEE).exists():
            raise DotsValidationError({"phone_number": ["An employee with this phone number already exists."]})
        nin_number = account_lifecycle.normalize_nin(nin_number)
        attrs["nin_number"] = nin_number
        account_lifecycle.ensure_nin_not_closed(nin_number)
        if EmployeeProfile.objects.filter(nin_number=nin_number).exists():
            raise DotsValidationError({"nin_number": ["NIN already exists. Please enter a unique NIN number."]})

        # Validate bank details if provided
        bank_fields = ["bank_name", "account_name", "account_number", "account_type"]
        bank_data_provided = any(attrs.get(field) for field in bank_fields)
        
        if bank_data_provided:
            # If any bank field is provided, all required bank fields must be provided
            if not all(attrs.get(field) for field in bank_fields):
                raise DotsValidationError({
                    "bank_details": ["If you provide bank details, all fields (bank_name, account_name, account_number, account_type) are required."]
                })

        return attrs

    def save(self, **kwargs):
        from api.core.sendmail import send_employee_welcome_email

        data = self.validated_data
        email = data["email"]
        phone_number = data["phone_number"]
        raw_password = _generate_secure_password()

        user = User.objects.create(
            email=email,
            phone_number=phone_number,
            role=User.Role.EMPLOYEE,
            username=User.generate_username(email, User.Role.EMPLOYEE),
            is_verified=True,
        )
        user.set_password(raw_password)
        user.save()

        employee_profile = EmployeeProfile.objects.create(
            user=user,
            first_name=data["first_name"],
            last_name=data["last_name"],
            profile_picture=data["profile_picture"],
            nin_number=data["nin_number"],
            date_of_birth=data["date_of_birth"],
            designation=data["designation"],
            industry=data["industry"],
        )

        # Create bank details if provided
        if all(data.get(field) for field in ["bank_name", "account_name", "account_number", "account_type"]):
            EmployeeBankDetail.objects.create(
                employee=employee_profile,
                bank_name=data["bank_name"],
                account_name=data["account_name"],
                account_number=data["account_number"],
                account_type=data["account_type"],
            )

        send_employee_welcome_email(employee_profile, email, raw_password)
        return employee_profile
class ReturnAddedEmployeeSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    bank_details = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeProfile
        fields = (
            "id",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "nin_number",
            "date_of_birth",
            "designation",
            "industry",
            "profile_picture",
            "bank_details",
        )

    def get_profile_picture(self, obj):
        if obj.profile_picture:
            from django.conf import settings as django_settings
            base = getattr(django_settings, "BASE_URL", "").rstrip("/")
            return f"{base}{obj.profile_picture.url}"
        return None
    
    def get_bank_details(self, obj):
        """Return bank details if available, otherwise None"""
        try:
            bd = obj.bank_detail
            return {
                "id": bd.id,
                "bank_name": bd.bank_name,
                "account_name": bd.account_name,
                "account_number": bd.account_number,
                "account_type": bd.account_type,
                "account_type_display": bd.get_account_type_display(),
            }
        except EmployeeBankDetail.DoesNotExist:
            return None


# ---------------------------------------------------------------------------
# Onboard Employee
# ---------------------------------------------------------------------------

class EmployeeLookupSerializer(serializers.ModelSerializer):
    """Returned by GET /employer/employees/onboard/?nin_number=&phone_number="""
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    full_name = serializers.CharField(read_only=True)
    already_onboarded = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeProfile
        fields = (
            "id",
            "full_name",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "nin_number",
            "date_of_birth",
            "designation",
            "industry",
            "profile_picture",
            "already_onboarded",
        )

    def get_profile_picture(self, obj):
        request = self.context.get("request")
        if obj.profile_picture:
            from django.conf import settings as django_settings
            base = getattr(django_settings, "BASE_URL", "").rstrip("/")
            return f"{base}{obj.profile_picture.url}"
        return None

    def get_already_onboarded(self, obj):
        """True if this employee is already actively employed at the requesting employer's company."""
        request = self.context.get("request")
        if not request:
            return False
        company = request.user.companies.first()
        if not company:
            return False
        return EmploymentRecord.objects.filter(
            employee=obj,
            company=company,
            status=EmploymentRecord.Status.ACTIVE,
        ).exists()

class OnboardEmployeeSerializer(serializers.Serializer):
    nin_number = serializers.CharField(
        required=True,
        error_messages={"required": "NIN number is required.", "blank": "NIN number is required."},
    )
    phone_number = serializers.CharField(
        required=True,
        error_messages={"required": "Phone number is required.", "blank": "Phone number is required."},
    )
    designation = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
        help_text="Defaults to the designation on the employee's profile if not provided.",
    )
    department = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
    )
    employment_type = serializers.ChoiceField(
        choices=EmploymentRecord.EmploymentType.choices,
        required=False,
        default=EmploymentRecord.EmploymentType.FULL_TIME,
    )
    salary = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
    )

    def validate(self, attrs):
        nin_number = attrs["nin_number"]
        phone_number = attrs["phone_number"]
        request = self.context["request"]

        # Resolve employee by NIN (closed accounts must rejoin first)
        nin_number = account_lifecycle.normalize_nin(nin_number)
        account_lifecycle.ensure_nin_not_closed(nin_number)
        try:
            employee_profile = EmployeeProfile.objects.select_related("user").get(
                nin_number=nin_number
            )
        except EmployeeProfile.DoesNotExist:
            raise DotsValidationError(
                {"nin_number": ["No employee found with this NIN number."]}
            )

        # Verify phone number matches the profile on record
        if employee_profile.user.phone_number != phone_number:
            raise DotsValidationError(
                {"phone_number": ["Phone number does not match the employee on record."]}
            )

        # Resolve the employer's company
        company = request.user.companies.first()
        if company is None:
            raise DotsValidationError(
                {"company": ["Your account is not linked to any company."]}
            )

        # Prevent duplicate active employment at the same company
        if EmploymentRecord.objects.filter(
            employee=employee_profile,
            company=company,
            status=EmploymentRecord.Status.ACTIVE,
        ).exists():
            raise DotsValidationError(
                {"nin_number": ["This employee is already actively employed at your company."]}
            )

        attrs["_employee_profile"] = employee_profile
        attrs["_company"] = company
        return attrs

    def save(self, **kwargs):
        from dateutil.relativedelta import relativedelta
        from django.conf import settings

        data = self.validated_data
        request = self.context["request"]
        employee_profile = data["_employee_profile"]
        start_date = employee_profile.created_at.date()
        review_due_months = getattr(settings, "REVIEW_DUE_MONTHS", 6)

        # Use provided designation, falling back to the one on the employee's profile
        designation = data.get("designation") or employee_profile.designation

        with transaction.atomic():
            # Re-check under a row lock so a concurrent account closure can't
            # leave an ACTIVE record on a closed account.
            employee_user = User.objects.select_for_update().get(pk=employee_profile.user_id)
            if employee_user.is_deleted:
                raise account_lifecycle.AccountLifecycleError(
                    "nin_belongs_to_closed_account",
                    account_lifecycle.CLOSED_ACCOUNT_NIN_MESSAGE,
                    field="nin_number",
                    http_status=409,
                )
            record = EmploymentRecord.objects.create(
                employee=employee_profile,
                company=data["_company"],
                start_date=start_date,
                status=EmploymentRecord.Status.ACTIVE,
                onboarded_by=request.user,
                review_due_date=start_date + relativedelta(months=review_due_months),
                department=data.get("department") or None,
                designation=designation,
                employment_type=data.get("employment_type", EmploymentRecord.EmploymentType.FULL_TIME),
                salary=data.get("salary"),
            )
        return record


class ReturnOnboardedEmployeeSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_nin = serializers.CharField(source="employee.nin_number", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    industry = serializers.CharField(source="employee.industry", read_only=True)
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "employee_name",
            "employee_nin",
            "company_name",
            "industry",
            "department",
            "designation",
            "employment_type",
            "employment_type_display",
            "salary",
            "start_date",
            "status",
            "status_display",
        )


# ---------------------------------------------------------------------------
# Company Employee List
# ---------------------------------------------------------------------------

class CompanyEmployeeRecordSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    first_name = serializers.CharField(source="employee.first_name", read_only=True)
    last_name = serializers.CharField(source="employee.last_name", read_only=True)
    full_name = serializers.CharField(source="employee.full_name", read_only=True)
    email = serializers.EmailField(source="employee.user.email", read_only=True)
    phone_number = serializers.CharField(source="employee.user.phone_number", read_only=True)
    nin_number = serializers.CharField(source="employee.nin_number", read_only=True)
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    industry = serializers.CharField(source="employee.industry", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    overall_rating = serializers.SerializerMethodField()

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "employee_id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone_number",
            "nin_number",
            "profile_picture",
            "overall_rating",
            "industry",
            "designation",
            "employment_type",
            "employment_type_display",
            "start_date",
        )

    def get_profile_picture(self, obj):
        pic = obj.employee.profile_picture
        if not pic:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(pic.url) if request else pic.url

    def get_overall_rating(self, obj):
        result = obj.employee.reviews.filter(is_visible=True).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        return round(avg, 2) if avg is not None else None


class EmployerDashboardTopPerformerSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    full_name = serializers.CharField(source="employee.full_name", read_only=True)
    designation = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "employee_id",
            "full_name",
            "designation",
            "profile_picture",
            "average_rating",
        )

    def get_designation(self, obj):
        return obj.designation or obj.employee.designation

    def get_profile_picture(self, obj):
        pic = obj.employee.profile_picture
        if not pic:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(pic.url) if request else pic.url

    def get_average_rating(self, obj):
        avg = getattr(obj, "average_rating", None)
        return round(avg, 2) if avg is not None else None


class EmployerActivitySerializer(serializers.ModelSerializer):
    action_display = serializers.CharField(source="get_action_display", read_only=True)
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_profile_picture = serializers.SerializerMethodField()
    employment_record_id = serializers.IntegerField(read_only=True)
    review_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = EmployerActivity
        fields = (
            "id",
            "action",
            "action_display",
            "title",
            "description",
            "employee_id",
            "employee_name",
            "employee_profile_picture",
            "employment_record_id",
            "review_id",
            "metadata",
            "created_at",
        )

    def get_employee_profile_picture(self, obj):
        if not obj.employee or not obj.employee.profile_picture:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.employee.profile_picture.url) if request else obj.employee.profile_picture.url


# ---------------------------------------------------------------------------
# Employee Full Detail (employer view)
# ---------------------------------------------------------------------------

class _ReviewSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    rating = serializers.IntegerField()
    title = serializers.CharField()
    feedback_text = serializers.CharField()
    category = serializers.CharField()
    category_display = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()

    def get_category_display(self, obj):
        return obj.get_category_display()


class EmployeeDetailSerializer(serializers.ModelSerializer):
    # --- personal ---
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    first_name = serializers.CharField(source="employee.first_name", read_only=True)
    last_name = serializers.CharField(source="employee.last_name", read_only=True)
    full_name = serializers.CharField(source="employee.full_name", read_only=True)
    email = serializers.EmailField(source="employee.user.email", read_only=True)
    phone_number = serializers.CharField(source="employee.user.phone_number", read_only=True)
    nin_number = serializers.CharField(source="employee.nin_number", read_only=True)
    date_of_birth = serializers.DateField(source="employee.date_of_birth", read_only=True)
    gender = serializers.CharField(source="employee.gender", read_only=True)
    gender_display = serializers.SerializerMethodField()
    profile_designation = serializers.CharField(source="employee.designation", read_only=True)
    industry = serializers.CharField(source="employee.industry", read_only=True)
    address = serializers.CharField(source="employee.address", read_only=True)
    city = serializers.CharField(source="employee.city", read_only=True)
    state = serializers.CharField(source="employee.state", read_only=True)
    country = serializers.CharField(source="employee.country", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    # --- employment ---
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    # --- bank ---
    bank_detail = serializers.SerializerMethodField()
    # --- ratings ---
    overall_rating = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    class Meta:
        model = EmploymentRecord
        fields = (
            # personal
            "employee_id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone_number",
            "nin_number",
            "profile_picture",
            "date_of_birth",
            "gender",
            "gender_display",
            "profile_designation",
            "industry",
            "address",
            "city",
            "state",
            "country",
            # employment record
            "id",
            "department",
            "designation",
            "employment_type",
            "employment_type_display",
            "salary",
            "start_date",
            "end_date",
            "status",
            "status_display",
            "notes",
            "offboard_review",
            # bank
            "bank_detail",
            # ratings
            "overall_rating",
            "reviews",
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        closed = instance.employee.user.is_deleted
        data["account_closed"] = closed
        if closed:
            # Closed accounts: only the employment record, name and reviews stay visible.
            for key in ("email", "phone_number", "nin_number", "profile_picture", "bank_detail"):
                if key in data:
                    data[key] = None
        return data

    def get_gender_display(self, obj):
        return obj.employee.get_gender_display() if obj.employee.gender else None

    def get_profile_picture(self, obj):
        pic = obj.employee.profile_picture
        if not pic:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(pic.url) if request else pic.url

    def get_bank_detail(self, obj):
        bd = getattr(obj.employee, "bank_detail", None)
        if not bd:
            return None
        return {
            "bank_name": bd.bank_name,
            "account_name": bd.account_name,
            "account_number": bd.account_number,
            "account_type": bd.account_type,
            "account_type_display": bd.get_account_type_display(),
        }

    def get_overall_rating(self, obj):
        result = obj.reviews.filter(is_visible=True).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        return round(avg, 2) if avg is not None else None

    def get_reviews(self, obj):
        qs = obj.reviews.filter(is_visible=True).order_by("-created_at")
        return _ReviewSerializer(qs, many=True).data


class EmployerEmployeeEmploymentHistorySerializer(serializers.ModelSerializer):
    """Serializer for previous employment records shown to employer on employee detail page."""

    company = serializers.SerializerMethodField()
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "company",
            "department",
            "designation",
            "employment_type",
            "employment_type_display",
            "salary",
            "start_date",
            "end_date",
            "status",
            "status_display",
            "offboard_review",
        )

    def get_company(self, obj):
        return {
            "id": obj.company_id,
            "company_name": obj.company.company_name,
            "city": obj.company.city,
            "country": obj.company.country,
        }


# ---------------------------------------------------------------------------
# Offboard Employee
# ---------------------------------------------------------------------------

class OffboardEmployeeSerializer(serializers.Serializer):
    review = serializers.CharField(
        help_text="Final comments on the employee at offboarding.",
    )


# ---------------------------------------------------------------------------
# Create Employee Review
# ---------------------------------------------------------------------------

class CreateEmployeeReviewSerializer(serializers.Serializer):
    employment_record_id = serializers.IntegerField()
    rating = serializers.IntegerField(min_value=1, max_value=5)
    feedback_text = serializers.CharField()

    def validate_employment_record_id(self, value):
        company = self.context["request"].user.companies.first()
        try:
            self._record = EmploymentRecord.objects.select_related(
                "employee", "employee__user", "company"
            ).get(pk=value, company=company)
        except EmploymentRecord.DoesNotExist:
            raise serializers.ValidationError("Employment record not found for your company.")
        if self._record.employee.user.is_deleted:
            raise serializers.ValidationError(
                "This employee closed their VettamHR account. Their records are read-only."
            )
        return value

    def save(self, **kwargs):
        record = self._record
        return PerformanceReview.objects.create(
            employment_record=record,
            employee=record.employee,
            company=record.company,
            reviewer=self.context["request"].user,
            rating=self.validated_data["rating"],
            feedback_text=self.validated_data["feedback_text"],
            category=PerformanceReview.Category.GENERAL,
        )


# ---------------------------------------------------------------------------
# Employee Review Status
# ---------------------------------------------------------------------------

class EmployeeReviewStatusSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    name = serializers.CharField(source="employee.full_name", read_only=True)
    email = serializers.EmailField(source="employee.user.email", read_only=True)
    phone_number = serializers.CharField(source="employee.user.phone_number", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    joining_date = serializers.DateField(source="start_date", read_only=True)
    review_due_date = serializers.SerializerMethodField()
    days_remaining = serializers.SerializerMethodField()
    has_reviewed = serializers.SerializerMethodField()
    review_status = serializers.SerializerMethodField()

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "employee_id",
            "name",
            "email",
            "phone_number",
            "profile_picture",
            "department",
            "designation",
            "joining_date",
            "review_due_date",
            "days_remaining",
            "has_reviewed",
            "review_status",
        )

    def _get_due_date(self, obj):
        import datetime as _dt
        def _to_date(v):
            # RawSQL COALESCE returns datetime on some DB drivers; coerce to date
            if isinstance(v, _dt.datetime):
                return v.date()
            return v

        # Prefer the annotation set by the view (most efficient path)
        if hasattr(obj, "effective_due_date") and obj.effective_due_date:
            return _to_date(obj.effective_due_date)
        # Fall back to stored DB field
        if obj.review_due_date:
            return _to_date(obj.review_due_date)
        # Final fallback: compute from start_date (covers any edge cases)
        from dateutil.relativedelta import relativedelta
        from django.conf import settings
        months = getattr(settings, "REVIEW_DUE_MONTHS", 6)
        return obj.start_date + relativedelta(months=months)

    def get_profile_picture(self, obj):
        pic = obj.employee.profile_picture
        if not pic:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(pic.url) if request else pic.url

    def get_review_due_date(self, obj):
        return self._get_due_date(obj)

    def get_days_remaining(self, obj):
        from datetime import date
        return (self._get_due_date(obj) - date.today()).days

    def get_has_reviewed(self, obj):
        return bool(getattr(obj, "has_reviewed", False))

    def get_review_status(self, obj):
        from datetime import date, timedelta
        from django.conf import settings
        today = date.today()
        due_soon_days = getattr(settings, "REVIEW_DUE_SOON_DAYS", 7)
        due_date = self._get_due_date(obj)
        days = (due_date - today).days
        if days < 0:
            return "overdue"
        if days <= due_soon_days:
            return "due_soon"
        return "upcoming"


# ---------------------------------------------------------------------------
# Employer Bank Details
# ---------------------------------------------------------------------------

class CompanyBankDetailSerializer(serializers.ModelSerializer):
    company_id = serializers.IntegerField(source="company.id", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    registration_number = serializers.CharField(source="company.registration_number", read_only=True)
    business_email = serializers.EmailField(source="company.business_email", read_only=True)
    company_phone = serializers.CharField(source="company.phone_number", read_only=True)
    address = serializers.CharField(source="company.address", read_only=True)
    city = serializers.CharField(source="company.city", read_only=True)
    state = serializers.CharField(source="company.state", read_only=True)
    country = serializers.CharField(source="company.country", read_only=True)
    account_type_display = serializers.CharField(source="get_account_type_display", read_only=True)

    class Meta:
        model = CompanyBankDetail
        fields = (
            "id",
            "company_id",
            "company_name",
            "registration_number",
            "business_email",
            "company_phone",
            "address",
            "city",
            "state",
            "country",
            "bank_name",
            "account_name",
            "account_number",
            "account_type",
            "account_type_display",
        )


# ---------------------------------------------------------------------------
# Employer Dispute List
# ---------------------------------------------------------------------------

class _EmployerDisputeReviewSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    rating = serializers.IntegerField()
    feedback_text = serializers.CharField()
    date = serializers.DateTimeField(source="created_at")


class EmployerDisputeSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    user_id = serializers.IntegerField(source="employee.user_id", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    review = _EmployerDisputeReviewSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Dispute
        fields = (
            "id",
            "employee_id",
            "user_id",
            "employee_name",
            "review",
            "reason",
            "status",
            "status_display",
            "final_decision",
            "created_at",
        )
