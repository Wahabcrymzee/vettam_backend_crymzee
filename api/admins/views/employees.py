from django.contrib.auth import get_user_model
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.utils import DotsValidationError
from api.admins.permissions import IsAdminUser, IsAdminOrSuperAdmin
from api.admins.serializers.employees import (
    AdminEmployeeListSerializer,
    AdminEmployeeDetailSerializer,
    AdminEmployeeUpdateSerializer,
    AdminEmployeeUpdateWithPasswordSerializer,
    AdminEmployeeStatsSerializer,
    AdminEmployeeReviewSerializer,
)
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.reviews.models import PerformanceReview
from api.companies.models import Company
from api.admins.models import AdminActivityLog
from api.admins.activity import log_activity
from api.employees.services import account_lifecycle


User = get_user_model()


class AdminEmployeeViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Admin Employee Management.
    
    GET /api/admin/employees/ - List employees with filters
    GET /api/admin/employees/<id>/ - Get employee details
    PATCH /api/admin/employees/<id>/ - Update employee
    GET /api/admin/employees/stats/ - Get employee statistics
    """
    serializer_class = AdminEmployeeListSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        """Return employees queryset with admin role filtering"""
        return EmployeeProfile.objects.select_related(
            "user"
        ).order_by("-created_at")

    def list(self, request, *args, **kwargs):
        """List employees with filtering and search"""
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
        """Get detailed employee information"""
        employee = get_object_or_404(EmployeeProfile, pk=pk)
        serializer = AdminEmployeeDetailSerializer(employee)
        return helper.SuccessResponse(serializer.data)

    def partial_update(self, request, pk=None):
        """Update employee information"""
        employee = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
        account_lifecycle.ensure_profile_not_closed(
            employee,
            message="This employee closed their account. Their details are read-only.",
        )
        serializer = AdminEmployeeUpdateWithPasswordSerializer(
            employee, data=request.data, partial=True, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        updated_employee = serializer.save()

        log_activity(
            request.user,
            AdminActivityLog.Action.EMPLOYEE_UPDATED,
            f"Updated employee '{updated_employee.full_name}' (ID: {updated_employee.id})",
            request=request,
            metadata={"employee_id": updated_employee.id, "changes": request.data},
        )

        # Return updated employee details
        detail_serializer = AdminEmployeeDetailSerializer(updated_employee)
        return helper.SuccessResponse({
            "message": f"Employee '{updated_employee.full_name}' updated successfully.",
            "employee": detail_serializer.data
        })

    @action(detail=False, methods=["GET"])
    def stats(self, request):
        """Get employee management statistics"""
        closed_employees = EmployeeProfile.objects.filter(
            user__account_status=User.AccountStatus.DELETED
        ).count()
        total_employees = EmployeeProfile.objects.count() - closed_employees

        # Active/inactive employees (closed accounts are counted separately)
        active_employees = EmployeeProfile.objects.filter(
            user__is_active=True
        ).count()
        inactive_employees = total_employees - active_employees
        
        # Total companies
        total_companies = Company.objects.count()
        
        # Average rating of all employees
        avg_rating_data = PerformanceReview.objects.filter(
            is_visible=True
        ).aggregate(avg=Avg("rating"))
        average_rating = round(avg_rating_data["avg"], 2) if avg_rating_data["avg"] else None
        
        stats_data = {
            "total_employees": total_employees,
            "active_employees": active_employees,
            "inactive_employees": inactive_employees,
            "closed_employees": closed_employees,
            "total_companies": total_companies,
            "average_rating_all_employees": average_rating,
        }
        
        serializer = AdminEmployeeStatsSerializer(stats_data)
        return helper.SuccessResponse(serializer.data)

    @action(detail=True, methods=["PATCH"])
    def deactivate(self, request, pk=None):
        """Deactivate employee user account"""
        employee = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
        account_lifecycle.ensure_profile_not_closed(
            employee,
            message="This employee closed their account. It is already inactive and read-only.",
        )
        
        if not employee.user.is_active:
            return helper.SuccessResponse({
                "message": f"Employee '{employee.full_name}' is already inactive."
            })
        
        employee.user.is_active = False
        employee.user.account_status = employee.user.AccountStatus.DEACTIVATED
        employee.user.save(update_fields=["is_active", "account_status"])

        log_activity(
            request.user,
            AdminActivityLog.Action.EMPLOYEE_DEACTIVATED,
            f"Deactivated employee '{employee.full_name}' (ID: {employee.id})",
            request=request,
            metadata={"employee_id": employee.id},
        )

        return helper.SuccessResponse({
            "message": f"Employee '{employee.full_name}' deactivated successfully."
        })

    @action(detail=True, methods=["PATCH"])
    def activate(self, request, pk=None):
        """Activate employee user account"""
        employee = get_object_or_404(EmployeeProfile.objects.select_related("user"), pk=pk)
        account_lifecycle.ensure_profile_not_closed(
            employee,
            message=(
                "This account was closed by the employee and can only be restored through an "
                "approved rejoin request."
            ),
        )
        
        if employee.user.is_active:
            return helper.SuccessResponse({
                "message": f"Employee '{employee.full_name}' is already active."
            })
        
        employee.user.is_active = True
        employee.user.account_status = employee.user.AccountStatus.ACTIVE
        employee.user.save(update_fields=["is_active", "account_status"])

        log_activity(
            request.user,
            AdminActivityLog.Action.EMPLOYEE_ACTIVATED,
            f"Activated employee '{employee.full_name}' (ID: {employee.id})",
            request=request,
            metadata={"employee_id": employee.id},
        )

        return helper.SuccessResponse({
            "message": f"Employee '{employee.full_name}' activated successfully."
        })

    @action(detail=True, methods=["GET"])
    def reviews(self, request, pk=None):
        """Get all reviews given to an employee by their current employer"""
        employee = get_object_or_404(EmployeeProfile, pk=pk)
        
        # Get the employee's current active employment record
        current_employment = EmploymentRecord.objects.filter(
            employee=employee,
            status=EmploymentRecord.Status.ACTIVE
        ).select_related("company").first()
        
        if not current_employment:
            return helper.SuccessResponse({
                "employee": {
                    "id": employee.id,
                    "name": employee.full_name,
                    "email": employee.user.email,
                },
                "message": "Employee is not currently employed",
                "reviews": [],
                "total_reviews": 0,
                "average_rating": None,
            })
        
        # Get all reviews for this employee from the current employer
        reviews = PerformanceReview.objects.filter(
            employee=employee,
            company=current_employment.company,
            is_visible=True
        ).select_related("company", "reviewer").order_by("-created_at")
        
        # Calculate statistics
        avg_rating = reviews.aggregate(avg=Avg("rating"))["avg"]
        
        serializer = AdminEmployeeReviewSerializer(reviews, many=True)
        
        return helper.SuccessResponse({
            "employee": {
                "id": employee.id,
                "name": employee.full_name,
                "email": employee.user.email,
                "designation": current_employment.designation,
                "department": current_employment.department,
            },
            "company": {
                "id": current_employment.company.id,
                "name": current_employment.company.company_name,
            },
            "reviews": serializer.data,
            "total_reviews": reviews.count(),
            "average_rating": round(avg_rating, 2) if avg_rating else None,
        })

    def _apply_filters(self, queryset, request):
        """Apply various filters to the employee queryset"""
        # Name filters
        first_name = request.query_params.get("first_name")
        if first_name:
            queryset = queryset.filter(first_name__icontains=first_name)
        
        last_name = request.query_params.get("last_name")
        if last_name:
            queryset = queryset.filter(last_name__icontains=last_name)
        
        full_name = request.query_params.get("full_name")
        if full_name:
            queryset = queryset.filter(
                first_name__icontains=full_name
            ) | queryset.filter(
                last_name__icontains=full_name
            )
        
        # Email filter
        email = request.query_params.get("email")
        if email:
            queryset = queryset.filter(user__email__icontains=email)
        
        # Designation filter
        designation = request.query_params.get("designation")
        if designation:
            queryset = queryset.filter(designation__icontains=designation)
        
        # Industry filter
        industry = request.query_params.get("industry")
        if industry:
            queryset = queryset.filter(industry__icontains=industry)
        
        # Company filter
        company_name = request.query_params.get("company_name")
        if company_name:
            # Filter through employment records
            company_ids = Company.objects.filter(
                company_name__icontains=company_name
            ).values_list("id", flat=True)
            active_employees = EmploymentRecord.objects.filter(
                company_id__in=company_ids,
                status=EmploymentRecord.Status.ACTIVE
            ).values_list("employee_id", flat=True)
            queryset = queryset.filter(id__in=active_employees)
        
        # Status filter (active/inactive)
        status = request.query_params.get("status")
        if status is not None:
            if status.lower() in ["active", "true", "1"]:
                queryset = queryset.filter(user__is_active=True)
            elif status.lower() in ["inactive", "false", "0"]:
                queryset = queryset.filter(user__is_active=False).exclude(user__account_status="deleted")
            elif status.lower() in ["deleted", "closed"]:
                queryset = queryset.filter(user__account_status="deleted")
        
        # Role filter (from User model)
        role = request.query_params.get("role")
        if role:
            queryset = queryset.filter(user__role=role)
        
        return queryset