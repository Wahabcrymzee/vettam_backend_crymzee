from django.db.models import Avg, Count, Q
from rest_framework import serializers

from api.employees.models import EmployeeProfile, EmployeeBankDetail
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview


class AdminEmployeeListSerializer(serializers.ModelSerializer):
    """Serializer for employee list view in admin panel"""
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    account_status = serializers.CharField(source="user.account_status", read_only=True)
    deleted_at = serializers.DateTimeField(source="user.deleted_at", read_only=True)
    status_display = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    current_company = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    
    class Meta:
        model = EmployeeProfile
        fields = [
            "id",
            "user_id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone_number",
            "designation",
            "industry",
            "is_active",
            "account_status",
            "deleted_at",
            "status_display",
            "current_company",
            "company_name",
            "average_rating",
            "created_at",
        ]
    
    def get_status_display(self, obj):
        """Get human readable status"""
        if obj.user.is_deleted:
            return "Closed"
        return "Active" if obj.user.is_active else "Inactive"
    
    def get_average_rating(self, obj):
        """Get average rating from reviews"""
        result = PerformanceReview.objects.filter(
            employee=obj,
            is_visible=True
        ).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        return round(avg, 2) if avg is not None else None
    
    def get_current_company(self, obj):
        """Get current company ID if employed"""
        active_record = EmploymentRecord.objects.filter(
            employee=obj,
            status=EmploymentRecord.Status.ACTIVE
        ).first()
        return active_record.company_id if active_record else None
    
    def get_company_name(self, obj):
        """Get current company name if employed"""
        active_record = EmploymentRecord.objects.filter(
            employee=obj,
            status=EmploymentRecord.Status.ACTIVE
        ).first()
        return active_record.company.company_name if active_record else None


class AdminEmployeeDetailSerializer(serializers.ModelSerializer):
    """Serializer for detailed employee view in admin panel"""
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    account_status = serializers.CharField(source="user.account_status", read_only=True)
    deleted_at = serializers.DateTimeField(source="user.deleted_at", read_only=True)
    status_display = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    total_reviews = serializers.SerializerMethodField()
    total_disputes = serializers.SerializerMethodField()
    employment_details = serializers.SerializerMethodField()
    bank_details = serializers.SerializerMethodField()
    
    class Meta:
        model = EmployeeProfile
        fields = [
            "id",
            "user_id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "phone_number",
            "nin_number",
            "date_of_birth",
            "gender",
            "designation",
            "industry",
            "address",
            "city",
            "state",
            "country",
            "is_active",
            "account_status",
            "deleted_at",
            "status_display",
            "average_rating",
            "total_reviews",
            "total_disputes",
            "employment_details",
            "bank_details",
            "created_at",
            "updated_at",
        ]
    
    def get_status_display(self, obj):
        if obj.user.is_deleted:
            return "Closed"
        return "Active" if obj.user.is_active else "Inactive"
    
    def get_average_rating(self, obj):
        result = PerformanceReview.objects.filter(
            employee=obj,
            is_visible=True
        ).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        return round(avg, 2) if avg is not None else None
    
    def get_total_reviews(self, obj):
        return PerformanceReview.objects.filter(employee=obj, is_visible=True).count()
    
    def get_total_disputes(self, obj):
        from api.disputes.models import Dispute
        return Dispute.objects.filter(employee=obj).count()
    
    def get_employment_details(self, obj):
        """Get all employment records for this employee"""
        records = EmploymentRecord.objects.filter(employee=obj).select_related("company")
        employment_data = []
        
        for record in records:
            employment_data.append({
                "id": record.id,
                "company_id": record.company_id,
                "company_name": record.company.company_name,
                "department": record.department,
                "designation": record.designation,
                "employment_type": record.get_employment_type_display(),
                "salary": str(record.salary) if record.salary else None,
                "start_date": record.start_date,
                "end_date": record.end_date,
                "status": record.get_status_display(),
                "joined_date": record.start_date,
            })
        
        return employment_data
    
    def get_bank_details(self, obj):
        """Get bank details if available"""
        if hasattr(obj, "bank_detail"):
            bank_detail = obj.bank_detail
            return {
                "bank_name": bank_detail.bank_name,
                "account_name": bank_detail.account_name,
                "account_number": bank_detail.account_number,
                "account_type": bank_detail.account_type,
            }
        return None


class AdminEmployeeUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating employee information in admin panel"""
    email = serializers.EmailField(source="user.email", required=False)
    phone_number = serializers.CharField(source="user.phone_number", required=False)
    is_active = serializers.BooleanField(source="user.is_active", required=False)
    
    class Meta:
        model = EmployeeProfile
        fields = [
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "designation",
            "industry",
            "address",
            "city",
            "state",
            "country",
            "is_active",
        ]
    
    def validate_email(self, value):
        """Validate email uniqueness (excluding current user)"""
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        instance = getattr(self, "instance", None)
        if instance and User.objects.active_identity().filter(email__iexact=value).exclude(
            pk=instance.user_id
        ).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        return value.lower()
    
    def validate_phone_number(self, value):
        """Validate phone number uniqueness (excluding current user)"""
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        instance = getattr(self, "instance", None)
        if instance and User.objects.active_identity().filter(phone_number__iexact=value).exclude(
            pk=instance.user_id
        ).exists():
            raise serializers.ValidationError(
                "A user with this phone number already exists."
            )
        return value
    
    def update(self, instance, validated_data):
        """Update both employee profile and user data"""
        user_data = {}
        
        # Extract user-related fields
        if "user" in validated_data:
            user_data = validated_data.pop("user")
        
        # Update employee profile fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        # Update user fields if provided
        if user_data:
            user = instance.user
            for attr, value in user_data.items():
                setattr(user, attr, value)
            if "is_active" in user_data:
                user.account_status = (
                    user.AccountStatus.ACTIVE if user.is_active else user.AccountStatus.DEACTIVATED
                )
            user.save()
        
        return instance


class AdminEmployeeUpdateWithPasswordSerializer(AdminEmployeeUpdateSerializer):
    """Serializer for updating employee information with admin password validation"""
    password = serializers.CharField(write_only=True)
    
    class Meta(AdminEmployeeUpdateSerializer.Meta):
        fields = AdminEmployeeUpdateSerializer.Meta.fields + ["password"]
    
    def validate_password(self, value):
        """Validate admin's password"""
        request = self.context.get('request')
        if not request or not request.user:
            raise serializers.ValidationError("Authentication required.")
        
        # Check if the provided password matches the admin's password
        if not request.user.check_password(value):
            raise serializers.ValidationError("Invalid password. Please enter your correct password to authorize this update.")
        
        return value
    
    def update(self, instance, validated_data):
        """Remove password from validated_data before updating"""
        validated_data.pop('password', None)  # Remove password field
        return super().update(instance, validated_data)


class AdminEmployeeStatsSerializer(serializers.Serializer):
    """Serializer for employee management statistics"""
    total_employees = serializers.IntegerField()
    active_employees = serializers.IntegerField()
    inactive_employees = serializers.IntegerField()
    closed_employees = serializers.IntegerField()
    total_companies = serializers.IntegerField()
    average_rating_all_employees = serializers.FloatField()


class AdminEmployeeReviewSerializer(serializers.ModelSerializer):
    """Serializer for reviews given to an employee by their employer"""
    reviewer_name = serializers.SerializerMethodField()
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    rating_display = serializers.SerializerMethodField()
    
    class Meta:
        model = PerformanceReview
        fields = [
            "id",
            "rating",
            "rating_display",
            "title",
            "feedback_text",
            "category",
            "category_display",
            "company_name",
            "reviewer_name",
            "is_visible",
            "created_at",
            "updated_at",
        ]
    
    def get_reviewer_name(self, obj):
        """Get reviewer name"""
        if obj.reviewer:
            if hasattr(obj.reviewer, 'admin_profile'):
                admin = obj.reviewer.admin_profile
                return f"{admin.first_name} {admin.last_name}"
            return obj.reviewer.email
        return "Anonymous"
    
    def get_rating_display(self, obj):
        """Format rating with stars"""
        return f"{obj.rating}/5 ⭐"