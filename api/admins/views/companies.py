from datetime import datetime
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.utils import DotsValidationError
from api.admins.permissions import IsAdminUser, IsAdminOrSuperAdmin, IsSuperAdmin
from api.admins.serializers.companies import (
    AdminCompanyListSerializer,
    AdminCompanyDetailSerializer,
    AdminCompanyUpdateSerializer,
    AdminCompanyUpdateWithPasswordSerializer,
    CompanyStatsSerializer,
)
from api.companies.models import Company
from api.employment.models import EmploymentRecord
from api.admins.models import AdminActivityLog
from api.admins.activity import log_activity


class AdminCompanyViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Admin Company Management.
    
    GET /api/admin/companies/ - List companies with filters
    GET /api/admin/companies/<id>/ - Get company details
    PATCH /api/admin/companies/<id>/ - Update company (Super Admin + Admin)
    DELETE /api/admin/companies/<id>/ - Delete company (Super Admin only)
    GET /api/admin/companies/stats/ - Get company statistics
    """
    serializer_class = AdminCompanyListSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        """Return companies queryset with admin role filtering"""
        # All admin roles can view companies
        return Company.objects.select_related("owner_user").order_by("-created_at")

    def list(self, request, *args, **kwargs):
        """List companies with filtering and search"""
        queryset = self.filter_queryset(self.get_queryset())
        
        # Apply filters
        queryset = self._apply_filters(queryset, request)
        
        # Pagination
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(
                self.paginator.get_paginated_response(serializer.data, json=True)
            )
        
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    def retrieve(self, request, pk=None):
        """Get detailed company information"""
        company = get_object_or_404(Company, pk=pk)
        serializer = AdminCompanyDetailSerializer(company)
        return helper.SuccessResponse(serializer.data)

    def partial_update(self, request, pk=None):
        """Update company information (Admin + Super Admin only)"""
        # Check permission
        if not self._can_edit_companies(request.user.admin_profile):
            raise DotsValidationError(
                {"permission": ["You don't have permission to edit companies."]}
            )
        
        company = get_object_or_404(Company, pk=pk)
        serializer = AdminCompanyUpdateWithPasswordSerializer(
            company, data=request.data, partial=True, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        updated_company = serializer.save()

        log_activity(
            request.user,
            AdminActivityLog.Action.COMPANY_UPDATED,
            f"Updated company '{updated_company.company_name}'",
            request=request,
            metadata={"company_id": updated_company.id, "changes": request.data},
        )

        # Return updated company details
        detail_serializer = AdminCompanyDetailSerializer(updated_company)
        return helper.SuccessResponse({
            "message": f"Company '{updated_company.company_name}' updated successfully.",
            "company": detail_serializer.data
        })

    def destroy(self, request, pk=None):
        """Delete company (Super Admin only)"""
        if request.user.admin_profile.admin_role != "super_admin":
            raise DotsValidationError(
                {"permission": ["Only Super Admin can delete companies."]}
            )
        
        company = get_object_or_404(Company, pk=pk)
        
        # Check if company has active employees
        active_employees = EmploymentRecord.objects.filter(
            company=company,
            status=EmploymentRecord.Status.ACTIVE
        ).count()
        
        if active_employees > 0:
            raise DotsValidationError({
                "company": [f"Cannot delete company with {active_employees} active employees. Deactivate company instead."]
            })
        
        company_name = company.company_name
        company_id = company.id
        company.delete()

        log_activity(
            request.user,
            AdminActivityLog.Action.COMPANY_DELETED,
            f"Deleted company '{company_name}' (ID: {company_id})",
            request=request,
            metadata={"company_id": company_id, "company_name": company_name},
        )

        return helper.SuccessResponse({
            "message": f"Company '{company_name}' deleted successfully."
        })

    @action(detail=False, methods=["GET"])
    def stats(self, request):
        """Get company management statistics"""
        total_companies = Company.objects.count()
        active_companies = Company.objects.filter(is_active=True).count()
        inactive_companies = total_companies - active_companies
        
        # Companies created this month
        month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        companies_this_month = Company.objects.filter(
            created_at__gte=month_start
        ).count()
        
        # Total staff across all companies
        total_staff = EmploymentRecord.objects.filter(
            status=EmploymentRecord.Status.ACTIVE
        ).count()
        
        stats_data = {
            "total_companies": total_companies,
            "active_companies": active_companies, 
            "inactive_companies": inactive_companies,
            "companies_this_month": companies_this_month,
            "total_staff_across_companies": total_staff,
        }
        
        serializer = CompanyStatsSerializer(stats_data)
        return helper.SuccessResponse(serializer.data)

    @action(detail=True, methods=["PATCH"])
    def activate(self, request, pk=None):
        """Activate company (Admin + Super Admin)"""
        if not self._can_edit_companies(request.user.admin_profile):
            raise DotsValidationError(
                {"permission": ["You don't have permission to activate companies."]}
            )
        
        company = get_object_or_404(Company, pk=pk)
        
        if company.is_active:
            return helper.SuccessResponse({
                "message": f"Company '{company.company_name}' is already active."
            })
        
        company.is_active = True
        company.save(update_fields=["is_active"])

        log_activity(
            request.user,
            AdminActivityLog.Action.COMPANY_ACTIVATED,
            f"Activated company '{company.company_name}' (ID: {company.id})",
            request=request,
            metadata={"company_id": company.id},
        )

        return helper.SuccessResponse({
            "message": f"Company '{company.company_name}' activated successfully."
        })

    @action(detail=True, methods=["PATCH"]) 
    def deactivate(self, request, pk=None):
        """Deactivate company (Admin + Super Admin)"""
        if not self._can_edit_companies(request.user.admin_profile):
            raise DotsValidationError(
                {"permission": ["You don't have permission to deactivate companies."]}
            )
        
        company = get_object_or_404(Company, pk=pk)
        
        if not company.is_active:
            return helper.SuccessResponse({
                "message": f"Company '{company.company_name}' is already inactive."
            })
        
        company.is_active = False
        company.save(update_fields=["is_active"])

        log_activity(
            request.user,
            AdminActivityLog.Action.COMPANY_DEACTIVATED,
            f"Deactivated company '{company.company_name}' (ID: {company.id})",
            request=request,
            metadata={"company_id": company.id},
        )

        return helper.SuccessResponse({
            "message": f"Company '{company.company_name}' deactivated successfully."
        })

    def _apply_filters(self, queryset, request):
        """Apply various filters to the company queryset"""
        # Company name filter
        company_name = request.query_params.get("company_name")
        if company_name:
            queryset = queryset.filter(company_name__icontains=company_name)
        
        # Email filter
        email = request.query_params.get("email")
        if email:
            queryset = queryset.filter(business_email__icontains=email)
        
        # Registration number filter
        registration_number = request.query_params.get("registration_number")
        if registration_number:
            queryset = queryset.filter(registration_number__icontains=registration_number)
        
        # Status filter
        status = request.query_params.get("status")
        if status is not None:
            if status.lower() in ["active", "true", "1"]:
                queryset = queryset.filter(is_active=True)
            elif status.lower() in ["inactive", "false", "0"]:
                queryset = queryset.filter(is_active=False)
        
        city = request.query_params.get("city")
        if city:
            queryset = queryset.filter(city__icontains=city)
        
        state = request.query_params.get("state")
        if state:
            queryset = queryset.filter(state__icontains=state)
        
        country = request.query_params.get("country")
        if country:
            queryset = queryset.filter(country__icontains=country)
        
        return queryset

    def _can_edit_companies(self, admin_profile):
        """Check if admin can edit companies"""
        return admin_profile.admin_role in ["super_admin", "admin"]