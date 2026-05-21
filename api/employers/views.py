from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import filters
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.response import Response

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployer
from api.employers.serializers import (
    CompanyEmployeeRecordSerializer,
    CreateEmployeeReviewSerializer,
    EmployeeDetailSerializer,
    EmployerAddEmployeeSerializer,
    OnboardEmployeeSerializer,
    ReturnAddedEmployeeSerializer,
    ReturnOnboardedEmployeeSerializer,
)
from api.employment.models import EmploymentRecord
from api.reviews.serializers import PerformanceReviewSerializer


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
