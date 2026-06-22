from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.support.models import Feedback, SupportTicket, TicketRemark

User = get_user_model()


class CreateSupportTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = ("subject", "category", "priority", "description")

    def create(self, validated_data):
        return SupportTicket.objects.create(
            user=self.context["request"].user,
            **validated_data,
        )


class UserTicketRemarkSerializer(serializers.ModelSerializer):
    """Serializer for ticket remarks visible to employee/employer"""
    admin_name = serializers.SerializerMethodField()

    class Meta:
        model = TicketRemark
        fields = ("id", "admin_name", "remark", "created_at")
        read_only_fields = ("id", "created_at")

    def get_admin_name(self, obj):
        """Get admin name from AdminProfile"""
        if obj.admin and hasattr(obj.admin, "admin_profile"):
            return obj.admin.admin_profile.full_name
        return "Support Team"


class SupportTicketSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    remarks = serializers.SerializerMethodField()

    class Meta:
        model = SupportTicket
        fields = (
            "id",
            "subject",
            "category",
            "category_display",
            "priority",
            "priority_display",
            "description",
            "status",
            "status_display",
            "remarks",
            "created_at",
            "updated_at",
            "closed_at",
        )

    def get_remarks(self, obj):
        """Get remarks with admin names"""
        remarks = obj.remarks.all()
        return UserTicketRemarkSerializer(remarks, many=True).data


class AdminTicketRemarkSerializer(serializers.ModelSerializer):
    admin_name = serializers.SerializerMethodField()
    admin_email = serializers.EmailField(source="admin.email", read_only=True)

    class Meta:
        model = TicketRemark
        fields = ("id", "admin_name", "admin_email", "remark", "created_at")
        read_only_fields = ("id", "created_at")

    def get_admin_name(self, obj):
        """Get admin full name from AdminProfile"""
        if obj.admin and hasattr(obj.admin, "admin_profile"):
            return obj.admin.admin_profile.full_name
        return obj.admin.email if obj.admin else "Unknown Admin"


class AdminTicketRemarkDetailSerializer(serializers.ModelSerializer):
    """Serializer for ticket remarks in detail view"""
    admin_name = serializers.SerializerMethodField()
    admin_email = serializers.EmailField(source="admin.email", read_only=True)

    class Meta:
        model = TicketRemark
        fields = ("id", "admin_name", "admin_email", "remark", "created_at")
        read_only_fields = ("id", "created_at")

    def get_admin_name(self, obj):
        """Get admin full name from AdminProfile"""
        if obj.admin and hasattr(obj.admin, "admin_profile"):
            return obj.admin.admin_profile.full_name
        return obj.admin.email if obj.admin else "Unknown Admin"


class AdminSupportTicketListSerializer(serializers.ModelSerializer):
    """Serializer for listing tickets in admin panel"""
    user_name = serializers.SerializerMethodField()
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_role = serializers.CharField(source="user.get_role_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            "id",
            "user_name",
            "user_email",
            "user_role",
            "subject",
            "category",
            "category_display",
            "priority",
            "priority_display",
            "status",
            "status_display",
            "created_at",
            "updated_at",
        )

    def get_user_name(self, obj):
        """Get user full name from their profile"""
        user = obj.user
        if user.role == "employee":
            if hasattr(user, "employee_profile"):
                return user.employee_profile.full_name
        elif user.role == "employer":
            if hasattr(user, "company"):
                company = user.companies.first()
                if company and company.owner_user == user:
                    return company.company_name
        return user.email


class AdminSupportTicketDetailSerializer(serializers.ModelSerializer):
    """Serializer for ticket details in admin panel"""
    user_name = serializers.SerializerMethodField()
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_role = serializers.CharField(source="user.get_role_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    remarks = serializers.SerializerMethodField()

    class Meta:
        model = SupportTicket
        fields = (
            "id",
            "user_name",
            "user_email",
            "user_role",
            "subject",
            "category",
            "category_display",
            "priority",
            "priority_display",
            "description",
            "status",
            "status_display",
            "remarks",
            "created_at",
            "updated_at",
            "closed_at",
        )
        read_only_fields = ("id", "created_at", "updated_at", "closed_at")

    def get_user_name(self, obj):
        """Get user full name from their profile"""
        user = obj.user
        if user.role == "employee":
            if hasattr(user, "employee_profile"):
                return user.employee_profile.full_name
        elif user.role == "employer":
            company = user.companies.first()
            if company and company.owner_user == user:
                return company.company_name
        return user.email

    def get_remarks(self, obj):
        remarks = obj.remarks.all()
        return AdminTicketRemarkDetailSerializer(remarks, many=True).data


class CloseTicketSerializer(serializers.Serializer):
    """Serializer for closing a ticket with remarks"""
    remarks = serializers.CharField(required=True)

    def validate_remarks(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Remarks cannot be empty")
        return value


class CreateFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = ("rating", "category", "feedback")

    def create(self, validated_data):
        return Feedback.objects.create(
            user=self.context["request"].user,
            **validated_data,
        )


class FeedbackSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Feedback
        fields = (
            "id",
            "rating",
            "category",
            "category_display",
            "feedback",
            "created_at",
        )
