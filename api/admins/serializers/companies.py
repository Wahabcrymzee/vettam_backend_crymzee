from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from api.companies.models import Company
from api.employment.models import EmploymentRecord

User = get_user_model()


class AdminCompanyListSerializer(serializers.ModelSerializer):
    """Serializer for company list view in admin panel"""
    status_display = serializers.SerializerMethodField()
    total_employees = serializers.SerializerMethodField()
    owner_email = serializers.EmailField(source="owner_user.email", read_only=True)
    owner_name = serializers.SerializerMethodField()
    
    class Meta:
        model = Company
        fields = [
            "id",
            "company_name",
            "business_email",
            "registration_number",
            "phone_number",
            "city",
            "state",
            "country",
            "is_active",
            "status_display",
            "total_employees",
            "owner_email",
            "owner_name",
            "created_at",
        ]
    
    def get_status_display(self, obj):
        """Get human readable status"""
        return "Active" if obj.is_active else "Inactive"
    
    def get_total_employees(self, obj):
        """Get count of active employees in this company"""
        return EmploymentRecord.objects.filter(
            company=obj,
            status=EmploymentRecord.Status.ACTIVE
        ).count()
    
    def get_owner_name(self, obj):
        """Get owner name from admin profile if available"""
        if hasattr(obj.owner_user, "admin_profile"):
            return obj.owner_user.admin_profile.full_name
        return obj.owner_user.email


class AdminCompanyDetailSerializer(serializers.ModelSerializer):
    """Serializer for detailed company view in admin panel"""
    status_display = serializers.SerializerMethodField()
    total_employees = serializers.SerializerMethodField()
    active_employees = serializers.SerializerMethodField()
    total_disputes = serializers.SerializerMethodField()
    total_reviews = serializers.SerializerMethodField()
    owner_details = serializers.SerializerMethodField()
    bank_details = serializers.SerializerMethodField()
    active_days = serializers.SerializerMethodField()

    class Meta:
        model = Company
        fields = [
            "id",
            "company_name",
            "business_email",
            "registration_number",
            "phone_number",
            "address",
            "city",
            "state",
            "country",
            "is_active",
            "status_display",
            "active_days",
            "total_employees",
            "active_employees",
            "total_disputes",
            "total_reviews",
            "owner_details",
            "bank_details",
            "created_at",
            "updated_at",
        ]
    
    def get_status_display(self, obj):
        return "Active" if obj.is_active else "Inactive"

    def get_active_days(self, obj):
        return (timezone.now().date() - obj.created_at.date()).days

    def get_total_employees(self, obj):
        return EmploymentRecord.objects.filter(company=obj).count()
    
    def get_active_employees(self, obj):
        return EmploymentRecord.objects.filter(
            company=obj,
            status=EmploymentRecord.Status.ACTIVE
        ).count()
    
    def get_total_disputes(self, obj):
        return obj.disputes.count()
    
    def get_total_reviews(self, obj):
        from api.reviews.models import PerformanceReview
        return PerformanceReview.objects.filter(company=obj).count()
    
    def get_owner_details(self, obj):
        """Get detailed owner information"""
        owner = obj.owner_user
        owner_data = {
            "id": owner.id,
            "email": owner.email,
            "phone_number": owner.phone_number,
            "is_verified": owner.is_verified,
            "is_active": owner.is_active,
            "joined_date": owner.created_at,
        }
        
        if hasattr(owner, "admin_profile"):
            owner_data.update({
                "admin_role": owner.admin_profile.admin_role,
                "full_name": owner.admin_profile.full_name,
            })
        
        return owner_data
    
    def get_bank_details(self, obj):
        """Get company bank details if available"""
        if hasattr(obj, "bank_detail"):
            bank_detail = obj.bank_detail
            return {
                "bank_name": bank_detail.bank_name,
                "account_name": bank_detail.account_name,
                "account_number": bank_detail.account_number,
                "account_type": bank_detail.account_type,
            }
        return None


class AdminCompanyUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating company information in admin panel"""
    
    class Meta:
        model = Company
        fields = [
            "company_name",
            "business_email",
            "registration_number", 
            "phone_number",
            "address",
            "city",
            "state", 
            "country",
            "is_active",
        ]
    
    def validate_business_email(self, value):
        """Validate business email uniqueness (excluding current company)"""
        instance = getattr(self, "instance", None)
        if Company.objects.filter(business_email__iexact=value).exclude(
            pk=instance.pk if instance else None
        ).exists():
            raise serializers.ValidationError(
                "A company with this business email already exists."
            )
        return value.lower()
    
    def validate_registration_number(self, value):
        """Validate registration number uniqueness (excluding current company)"""
        instance = getattr(self, "instance", None)
        if Company.objects.filter(registration_number__iexact=value).exclude(
            pk=instance.pk if instance else None
        ).exists():
            raise serializers.ValidationError(
                "A company with this registration number already exists."
            )
        return value


class AdminCompanyUpdateWithPasswordSerializer(AdminCompanyUpdateSerializer):
    """Serializer for updating company information with admin password validation"""
    password = serializers.CharField(write_only=True)
    
    class Meta(AdminCompanyUpdateSerializer.Meta):
        fields = AdminCompanyUpdateSerializer.Meta.fields + ["password"]
    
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


class CompanyStatsSerializer(serializers.Serializer):
    """Serializer for company management statistics"""
    total_companies = serializers.IntegerField()
    active_companies = serializers.IntegerField()
    inactive_companies = serializers.IntegerField()
    companies_this_month = serializers.IntegerField()
    total_staff_across_companies = serializers.IntegerField()