from django.db.models import Count, Q
from rest_framework import serializers

from api.companies.models import Company
from api.disputes.models import Dispute
from api.employers.models import EmployerActivity
from api.employment.models import EmploymentRecord


class RecentCompanySerializer(serializers.ModelSerializer):
    """Serializer for recent companies in dashboard"""
    total_employees = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    
    class Meta:
        model = Company
        fields = [
            "id",
            "company_name",
            "business_email",
            "registration_number",
            "total_employees",
            "is_active",
            "status_display",
            "created_at",
        ]
    
    def get_total_employees(self, obj):
        """Get count of active employees in this company"""
        return EmploymentRecord.objects.filter(
            company=obj,
            status=EmploymentRecord.Status.ACTIVE
        ).count()
    
    def get_status_display(self, obj):
        """Get human readable status"""
        return "Active" if obj.is_active else "Inactive"


class RecentDisputeSerializer(serializers.ModelSerializer):
    """Serializer for recent disputes in dashboard"""
    dispute_type_display = serializers.CharField(source="get_dispute_type_display", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    
    class Meta:
        model = Dispute
        fields = [
            "id",
            "dispute_type",
            "dispute_type_display",
            "title",
            "reason",
            "employee_name",
            "company_name",
            "status",
            "priority",
            "created_at",
        ]


class RecentActivitySerializer(serializers.ModelSerializer):
    """Serializer for recent employer activities in dashboard"""
    action_display = serializers.CharField(source="get_action_display", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    
    class Meta:
        model = EmployerActivity
        fields = [
            "id",
            "action",
            "action_display", 
            "title",
            "description",
            "employee_name",
            "company_name",
            "created_at",
        ]


class AdminDashboardSerializer(serializers.Serializer):
    """Main admin dashboard serializer"""
    # Statistics
    total_companies = serializers.IntegerField()
    total_employees = serializers.IntegerField()
    total_active_disputes = serializers.IntegerField()
    total_closed_disputes = serializers.IntegerField()
    
    # Recent data
    recent_companies = RecentCompanySerializer(many=True, read_only=True)
    recent_disputes = RecentDisputeSerializer(many=True, read_only=True)
    recent_activities = RecentActivitySerializer(many=True, read_only=True)
    
    # Role-specific data (Super Admin gets more details)
    admin_role = serializers.CharField(read_only=True)
    available_actions = serializers.ListField(child=serializers.CharField(), read_only=True)