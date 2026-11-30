from datetime import date

from django.db.models import Avg, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import filters
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin
from rest_framework.response import Response
from rest_framework import status

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployer
from api.core.utils import DotsValidationError
from api.employers.serializers import (
    CompanyBankDetailSerializer,
    CompanyEmployeeRecordSerializer,
    CreateEmployeeReviewSerializer,
    EmployeeDetailSerializer,
    EmployerEmployeeEmploymentHistorySerializer,
    EmployerActivitySerializer,
    EmployerDashboardTopPerformerSerializer,
    EmployeeLookupSerializer,
    EmployeeReviewStatusSerializer,
    EmployerAddEmployeeSerializer,
    EmployerDisputeSerializer,
    OffboardEmployeeSerializer,
    OnboardEmployeeSerializer,
    ReturnAddedEmployeeSerializer,
    ReturnOnboardedEmployeeSerializer,
)
from api.employees.models import EmployeeProfile
from api.employees.services import account_lifecycle
from api.employees.serializers import EmployeeDisputeMessageSerializer
from api.employers.models import EmployerActivity
from api.employment.models import EmploymentRecord
from api.disputes.models import Dispute, DisputeMessage
from api.reviews.models import PerformanceReview
from api.reviews.serializers import PerformanceReviewSerializer


def record_employer_activity(
    *,
    company,
    actor,
    action,
    title,
    description=None,
    employee=None,
    employment_record=None,
    review=None,
    metadata=None,
):
    if company is None:
        return None
    return EmployerActivity.objects.create(
        company=company,
        actor=actor,
        action=action,
        title=title,
        description=description,
        employee=employee,
        employment_record=employment_record,
        review=review,
        metadata=metadata or {},
    )


class EmployerDashboardViewSet(GenericDotsViewSet):
    permission_classes = [IsEmployer]

    def retrieve(self, request):
        company = request.user.companies.first()
        if not company:
            return helper.SuccessResponse({
                "total_employees": 0,
                "new_hires_this_month": 0,
                "average_rating": None,
                "top_performers": [],
                "recent_activities": [],
            })

        today = timezone.localdate()
        month_start = today.replace(day=1)

        active_records = EmploymentRecord.objects.filter(
            company=company,
            status=EmploymentRecord.Status.ACTIVE,
        )

        total_employees = active_records.count()
        new_hires_this_month = active_records.filter(
            start_date__gte=month_start,
            start_date__lte=today,
        ).count()

        average_rating = PerformanceReview.objects.filter(
            company=company,
            employment_record__status=EmploymentRecord.Status.ACTIVE,
            is_visible=True,
        ).aggregate(avg=Avg("rating"))["avg"]

        top_performers = (
            active_records
            .select_related("employee")
            .annotate(
                average_rating=Avg(
                    "reviews__rating",
                    filter=Q(reviews__is_visible=True),
                )
            )
            .filter(average_rating__isnull=False)
            .order_by("-average_rating", "employee__first_name", "employee__last_name")[:3]
        )
        recent_activities = (
            EmployerActivity.objects
            .filter(company=company)
            .select_related("employee", "employment_record", "review")
            .order_by("-created_at")[:3]
        )

        return helper.SuccessResponse({
            "total_employees": total_employees,
            "new_hires_this_month": new_hires_this_month,
            "average_rating": round(average_rating, 2) if average_rating is not None else None,
            "top_performers": EmployerDashboardTopPerformerSerializer(
                top_performers,
                many=True,
                context={"request": request},
            ).data,
            "recent_activities": EmployerActivitySerializer(
                recent_activities,
                many=True,
                context={"request": request},
            ).data,
        })


class EmployeeLookupViewSet(GenericDotsViewSet):
    """POST /employer/employees/lookup/  — look up a user by NIN + phone number before onboarding."""
    serializer_class = EmployeeLookupSerializer
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        nin_number = (request.data.get("nin_number") or "").strip()
        phone_number = (request.data.get("phone_number") or "").strip()

        if not nin_number or not phone_number:
            raise DotsValidationError(
                {"detail": ["Both nin_number and phone_number are required."]}
            )

        nin_number = account_lifecycle.normalize_nin(nin_number)
        account_lifecycle.ensure_nin_not_closed(nin_number)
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
        company = request.user.companies.first()
        record_employer_activity(
            company=company,
            actor=request.user,
            action=EmployerActivity.Action.EMPLOYEE_ADDED,
            title="New employee registered",
            description=f"{employee_profile.full_name} was registered as an employee.",
            employee=employee_profile,
            metadata={
                "employee_id": employee_profile.id,
                "employee_name": employee_profile.full_name,
            },
        )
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
        record_employer_activity(
            company=record.company,
            actor=request.user,
            action=EmployerActivity.Action.EMPLOYEE_ONBOARDED,
            title="Employee onboarded",
            description=f"{record.employee.full_name} was onboarded.",
            employee=record.employee,
            employment_record=record,
            metadata={
                "employment_record_id": record.id,
                "employee_id": record.employee_id,
                "designation": record.designation,
                "employment_type": record.employment_type,
            },
        )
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
        serializer = OffboardEmployeeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review_text = serializer.validated_data["review"]
        record.status = EmploymentRecord.Status.OFFBOARDED
        record.end_date = date.today()
        record.offboarded_by = request.user
        record.offboard_review = review_text
        record.save(
            update_fields=["status", "end_date", "offboarded_by", "offboard_review"]
        )
        record_employer_activity(
            company=record.company,
            actor=request.user,
            action=EmployerActivity.Action.EMPLOYEE_OFFBOARDED,
            title="Employee offboarded",
            description=f"{record.employee.full_name} was offboarded.",
            employee=record.employee,
            employment_record=record,
            metadata={
                "employment_record_id": record.id,
                "employee_id": record.employee_id,
                "end_date": record.end_date.isoformat(),
                "offboard_review": review_text,
            },
        )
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

    @action(detail=True, methods=["GET"], url_path="employment-history")
    def employment_history(self, request, pk=None):
        """
        Return current employment details plus previous employment records for
        the employee represented by this company's employment record.
        """
        company = request.user.companies.first()
        record = get_object_or_404(
            EmploymentRecord.objects.select_related("employee", "company"),
            pk=pk,
            company=company,
        )

        subscription = getattr(company, "subscription", None)
        if not subscription or not subscription.has_access("employment_history_tracking"):
            return Response(
                {
                    "detail": "Employment history tracking is not available in your current plan.",
                    "feature": "employment_history_tracking",
                    "available_in_plans": ["Professional", "Enterprise"],
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        current_record_serializer = EmployerEmployeeEmploymentHistorySerializer(
            record,
            context={"request": request},
        )

        previous_records = (
            EmploymentRecord.objects
            .filter(employee=record.employee)
            .exclude(pk=record.pk)
            .filter(
                Q(status__in=[
                    EmploymentRecord.Status.OFFBOARDED,
                    EmploymentRecord.Status.RESIGNED,
                    EmploymentRecord.Status.TERMINATED,
                ]) | Q(end_date__isnull=False)
            )
            .select_related("company")
            .order_by("-start_date", "-id")
        )

        serializer = EmployerEmployeeEmploymentHistorySerializer(
            previous_records,
            many=True,
            context={"request": request},
        )
        return helper.SuccessResponse(
            {
                "employee_id": record.employee_id,
                "employment_record_id": record.id,
                "current_employment": current_record_serializer.data,
                "history": serializer.data,
            }
        )


class EmployerCreateReviewViewSet(GenericDotsViewSet):
    serializer_class = PerformanceReviewSerializer
    serializer_create_class = CreateEmployeeReviewSerializer
    permission_classes = [IsEmployer]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = serializer.save()
        record_employer_activity(
            company=review.company,
            actor=request.user,
            action=EmployerActivity.Action.REVIEW_CREATED,
            title="Performance review submitted",
            description=f"{review.employee.full_name} received a {review.rating}/5 review.",
            employee=review.employee,
            employment_record=review.employment_record,
            review=review,
            metadata={
                "review_id": review.id,
                "employment_record_id": review.employment_record_id,
                "employee_id": review.employee_id,
                "rating": review.rating,
            },
        )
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

    def _get_company_dispute(self, pk):
        company = self.request.user.companies.first()
        return get_object_or_404(
            Dispute.objects.select_related("company", "review", "employment_record"),
            pk=pk,
            company=company,
        )

    @action(detail=True, methods=["GET"], url_path="messages")
    def messages(self, request, pk=None):
        """Get all messages between employer and admin for a specific dispute."""
        dispute = self._get_company_dispute(pk)
        queryset = (
            DisputeMessage.objects.filter(
                dispute=dispute,
                recipient_type=DisputeMessage.RecipientType.EMPLOYER,
            )
            .select_related("sender")
            .order_by("created_at")
        )
        serializer = EmployeeDisputeMessageSerializer(queryset, many=True, context={"request": request})
        return helper.SuccessResponse({"data": serializer.data})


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
