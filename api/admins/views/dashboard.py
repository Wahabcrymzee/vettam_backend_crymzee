from datetime import datetime, timedelta
from django.db.models import Count, Q
from django.utils import timezone

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.admins.permissions import IsAdminUser
from api.admins.serializers.dashboard import (
    AdminDashboardSerializer,
    RecentCompanySerializer,
    RecentDisputeSerializer,
    RecentActivitySerializer,
)
from api.companies.models import Company
from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile
from api.employers.models import EmployerActivity
from api.employment.models import EmploymentRecord


class AdminDashboardViewSet(GenericDotsViewSet):
    """
    Admin Dashboard endpoint.
    
    GET /api/admin/dashboard/
    
    Returns role-based dashboard data with statistics and recent items.
    """
    serializer_class = AdminDashboardSerializer
    permission_classes = [IsAdminUser]

    def retrieve(self, request, *args, **kwargs):
        """Get dashboard data based on admin role"""
        admin_profile = request.user.admin_profile
        admin_role = admin_profile.admin_role
        
        # Get basic statistics
        total_companies = Company.objects.count()
        total_employees = EmployeeProfile.objects.exclude(user__account_status="deleted").count()
        total_active_disputes = Dispute.objects.filter(
            status__in=[Dispute.Status.OPEN, Dispute.Status.INVESTIGATING]
        ).count()
        total_closed_disputes = Dispute.objects.filter(
            status__in=[Dispute.Status.RESOLVED, Dispute.Status.REJECTED]
        ).count()
        
        # Get recent companies (latest 5)
        recent_companies = Company.objects.order_by("-created_at")[:5]
        
        # Get recent disputes (latest 5)
        recent_disputes = Dispute.objects.select_related(
            "employee", "company"
        ).order_by("-created_at")[:5]
        
        # Get recent activities (latest 5)
        recent_activities = EmployerActivity.objects.select_related(
            "employee", "company"
        ).order_by("-created_at")[:5]
        
        # Role-specific available actions
        available_actions = self._get_available_actions(admin_role)
        
        dashboard_data = {
            "total_companies": total_companies,
            "total_employees": total_employees, 
            "total_active_disputes": total_active_disputes,
            "total_closed_disputes": total_closed_disputes,
            "recent_companies": RecentCompanySerializer(recent_companies, many=True).data,
            "recent_disputes": RecentDisputeSerializer(recent_disputes, many=True).data,
            "recent_activities": RecentActivitySerializer(recent_activities, many=True).data,
            "admin_role": admin_role,
            "available_actions": available_actions,
        }
        
        # Role-specific modifications
        if admin_role == "dispute_manager":
            # Dispute Manager gets dispute-focused dashboard
            dashboard_data = self._get_dispute_manager_dashboard(dashboard_data)
        elif admin_role == "admin":
            # Admin gets operational dashboard
            dashboard_data = self._get_admin_dashboard(dashboard_data)
        # Super Admin gets full dashboard (no modifications needed)
        
        return helper.SuccessResponse(dashboard_data)
    
    def _get_available_actions(self, admin_role):
        """Get list of available actions based on admin role"""
        base_actions = ["view_dashboard", "view_disputes"]
        
        if admin_role == "super_admin":
            return [
                "view_dashboard", "manage_companies", "manage_employees", 
                "manage_disputes", "manage_admins", "view_analytics", 
                "manage_subscriptions", "view_activity_logs", "system_actions"
            ]
        elif admin_role == "admin":
            return [
                "view_dashboard", "manage_companies", "manage_employees",
                "manage_disputes", "view_analytics", "limited_admin_actions"
            ]
        else:  # dispute_manager
            return [
                "view_dashboard", "view_companies", "view_employees", 
                "manage_disputes", "dispute_communication"
            ]
    
    def _get_dispute_manager_dashboard(self, dashboard_data):
        """Modify dashboard for Dispute Manager role"""
        # Focus on dispute-related metrics
        dashboard_data["my_assigned_disputes"] = 0  # TODO: Add when dispute assignment is implemented
        dashboard_data["disputes_resolved_this_week"] = Dispute.objects.filter(
            status__in=[Dispute.Status.RESOLVED, Dispute.Status.REJECTED],
            resolved_at__gte=timezone.now() - timedelta(days=7)
        ).count()
        
        # Limit recent activities to dispute-related only
        dispute_activities = EmployerActivity.objects.filter(
            action=EmployerActivity.Action.EMPLOYEE_OFFBOARDED  # This might relate to disputes
        ).select_related("employee", "company").order_by("-created_at")[:5]
        
        dashboard_data["recent_activities"] = RecentActivitySerializer(dispute_activities, many=True).data
        
        return dashboard_data
    
    def _get_admin_dashboard(self, dashboard_data):
        """Modify dashboard for Admin role"""
        # Add operational metrics
        dashboard_data["active_companies"] = Company.objects.filter(is_active=True).count()
        dashboard_data["companies_this_month"] = Company.objects.filter(
            created_at__gte=timezone.now().replace(day=1)
        ).count()
        
        return dashboard_data