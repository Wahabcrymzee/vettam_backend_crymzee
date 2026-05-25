from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import filters
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.response import Response

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployer
from api.core.utils import DotsValidationError
from api.employers.serializers import (
    CompanyBankDetailSerializer,
    CompanyEmployeeRecordSerializer,
    CreateEmployeeReviewSerializer,
    EmployeeDetailSerializer,
    EmployeeLookupSerializer,
    EmployeeReviewStatusSerializer,
    EmployerAddEmployeeSerializer,
    EmployerDisputeSerializer,
    OnboardEmployeeSerializer,
    ReturnAddedEmployeeSerializer,
    ReturnOnboardedEmployeeSerializer,
)
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.disputes.models import Dispute
from api.reviews.serializers import PerformanceReviewSerializer


class EmployeeLookupViewSet(GenericDotsViewSet):
    """POST /employer/employees/lookup/  — look up a user by NIN + phone number before onboarding."""
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        nin_number = (request.data.get("nin_number") or "").strip()
        phone_number = (request.data.get("phone_number") or "").strip()

        if not nin_number or not phone_number:
            raise DotsValidationError(
                {"detail": ["Both nin_number and phone_number are required."]}
            )

        try:
            employee_profile = EmployeeProfile.objects.select_related("user").get(
                nin_number=nin_number
            )
        except EmployeeProfile.DoesNotExist:
            raise DotsValidationError({"nin_number": ["No user found with this NIN number."]})

        stored_phone = (employee_profile.user.phone_number or "").strip()
        if stored_phone != phone_number:
            raise DotsValidationError(
                {"phone_number": ["Phone number does not match the user on record."]}
            )

        serializer = EmployeeLookupSerializer(employee_profile, context={"request": request})
        return helper.SuccessResponse(serializer.data)


class EmployerManageEmployeeViewSet(GenericDotsViewSet):
    serializer_class = ReturnAddedEmployeeSerializer
    serializer_create_class = EmployerAddEmployeeSerializer
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        employee_profile = serializer.save()
        return helper.SuccessResponse(
            ReturnAddedEmployeeSerializer(employee_profile).data
        )


class OnboardEmployeeViewSet(GenericDotsViewSet):
    serializer_class = ReturnOnboardedEmployeeSerializer
    serializer_create_class = OnboardEmployeeSerializer
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = serializer.save()
        return helper.SuccessResponse(
            ReturnOnboardedEmployeeSerializer(record).data
        )


class EmployerEmployeeViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = CompanyEmployeeRecordSerializer
    permission_classes = [IsEmployer]
    filter_backends = (filters.SearchFilter,)
    search_fields = [
        "employee__first_name",
        "employee__last_name",
        "department",
        "designation",
        "employee__user__phone_number",
        "employee__user__email",
    ]

    def get_queryset(self):
        company = self.request.user.companies.first()
        if not company:
            return EmploymentRecord.objects.none()
        return (
            EmploymentRecord.objects
            .filter(company=company, status=EmploymentRecord.Status.ACTIVE)
            .select_related("employee", "employee__user")
            .order_by("-start_date", "-id")
        )

    def list(self, request, *args, **kwargs):
        company = request.user.companies.first()
        total_employees = (
            EmploymentRecord.objects
            .filter(company=company, status=EmploymentRecord.Status.ACTIVE)
            .count() if company else 0
        )
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            paginated = self.paginator.get_paginated_response(serializer.data, json=True)
            paginated["total_employees"] = total_employees
            return helper.SuccessResponse(paginated)
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data, "total_employees": total_employees})

    @action(detail=True, methods=["PATCH"], url_path="offboard")
    def offboard(self, request, pk=None):
        company = request.user.companies.first()
        record = get_object_or_404(
            EmploymentRecord,
            pk=pk,
            company=company,
            status=EmploymentRecord.Status.ACTIVE,
        )
        record.status = EmploymentRecord.Status.OFFBOARDED
        record.end_date = date.today()
        record.offboarded_by = request.user
        record.save(update_fields=["status", "end_date", "offboarded_by"])
        return helper.SuccessResponse({"message": "Employee offboarded successfully."})

    @action(detail=True, methods=["GET"], url_path="detail")
    def retrieve_detail(self, request, pk=None):
        company = request.user.companies.first()
        record = get_object_or_404(
            EmploymentRecord.objects.select_related(
                "employee",
                "employee__user",
                "employee__bank_detail",
            ),
            pk=pk,
            company=company,
        )
        serializer = EmployeeDetailSerializer(record, context={"request": request})
        return helper.SuccessResponse(serializer.data)


class EmployerCreateReviewViewSet(GenericDotsViewSet):
    serializer_class = PerformanceReviewSerializer
    serializer_create_class = CreateEmployeeReviewSerializer
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = serializer.save()
        return helper.SuccessResponse(PerformanceReviewSerializer(review).data)


class EmployeeReviewStatusViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = EmployeeReviewStatusSerializer
    permission_classes = [IsEmployer]

    def get_queryset(self):
        from datetime import timedelta
        from django.conf import settings
        from django.db.models import Exists, OuterRef
        from django.db.models.expressions import RawSQL
        from api.reviews.models import PerformanceReview

        company = self.request.user.companies.first()
        if not company:
            return EmploymentRecord.objects.none()

        due_months = getattr(settings, "REVIEW_DUE_MONTHS", 6)
        due_soon_days = getattr(settings, "REVIEW_DUE_SOON_DAYS", 7)
        today = date.today()
        due_soon_cutoff = today + timedelta(days=due_soon_days)

        # has_reviewed: informational annotation — shown in response, not used to filter
        has_reviewed = Exists(
            PerformanceReview.objects.filter(employment_record=OuterRef("pk"))
        )

        # effective_due_date: use stored review_due_date if set, else compute from start_date
        effective_due_date = RawSQL(
            f"COALESCE(review_due_date, start_date + INTERVAL '{due_months} months')",
            [],
        )

        qs = (
            EmploymentRecord.objects
            .filter(company=company, status=EmploymentRecord.Status.ACTIVE)
            .select_related("employee", "employee__user")
            .annotate(
                has_reviewed=has_reviewed,
                effective_due_date=effective_due_date,
            )
        )

        status_filter = self.request.query_params.get("status")
        if status_filter == "overdue":
            qs = qs.filter(effective_due_date__lt=today)
        elif status_filter == "due_soon":
            qs = qs.filter(
                effective_due_date__gte=today,
                effective_due_date__lte=due_soon_cutoff,
            )
        elif status_filter == "upcoming":
            qs = qs.filter(effective_due_date__gt=due_soon_cutoff)
        # no status → return all active employees

        return qs.order_by("effective_due_date")


class EmployerDisputeListViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = EmployerDisputeSerializer
    permission_classes = [IsEmployer]

    def get_queryset(self):
        company = self.request.user.companies.first()
        if not company:
            return Dispute.objects.none()
        return (
            Dispute.objects
            .filter(company=company, dispute_type=Dispute.DisputeType.REVIEW)
            .select_related("employee", "review")
            .order_by("-created_at")
        )


class EmployerBankDetailViewSet(GenericDotsViewSet):
    permission_classes = [IsEmployer]

    def retrieve(self, request):
        company = request.user.companies.select_related("bank_detail").first()
        if not company:
            return helper.SuccessResponse(None)
        bank_detail = getattr(company, "bank_detail", None)
        if not bank_detail:
            return helper.SuccessResponse(None)
        return helper.SuccessResponse(
            CompanyBankDetailSerializer(bank_detail).data
        )
