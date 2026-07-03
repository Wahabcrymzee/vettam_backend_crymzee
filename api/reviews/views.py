from django.shortcuts import get_object_or_404
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated
import logging

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployee
from api.disputes.models import Dispute
from api.reviews.models import PerformanceReview
from api.reviews.serializers import (
    DisputeSerializer,
    PerformanceReviewSerializer,
    RaiseDisputeSerializer,
)
from api.notifications.models import Notification
from api.notifications.services import notify_user

logger = logging.getLogger(__name__)


class PerformanceReviewListViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = PerformanceReviewSerializer
    permission_classes = [IsAuthenticated, IsEmployee]

    def get_queryset(self):
        return (
            PerformanceReview.objects.filter(
                employee=self.request.user.employee_profile,
                is_visible=True,
            )
            .select_related("company", "reviewer")
            .order_by("-created_at")
        )


class RaiseDisputeViewSet(GenericDotsViewSet):
    permission_classes = [IsAuthenticated, IsEmployee]

    def create(self, request, review_id=None):
        review = get_object_or_404(PerformanceReview, pk=review_id)
        serializer = RaiseDisputeSerializer(
            data=request.data,
            context={"request": request, "review": review},
        )
        serializer.is_valid(raise_exception=True)
        dispute = serializer.save()
        dispute = Dispute.objects.select_related(
            "company__owner_user",
            "employee",
            "review__employment_record",
        ).get(pk=dispute.pk)

        # Notification is sent to the company owner (employer), not the employee.
        employer_user = dispute.company.owner_user
        employee_profile = request.user.employee_profile
        employee_name = employee_profile.full_name

        reason_preview = dispute.reason[:100]
        if len(dispute.reason) > 100:
            reason_preview += "..."

        notification = notify_user(
            user=employer_user,
            title=f"New Dispute: {dispute.title}",
            body=f"Employee {employee_name} raised a dispute: {reason_preview}",
            notification_type=Notification.NotificationType.DISPUTE_RAISED,
            is_priority=True,
            ref_id=dispute.id,
            data={
                "employee_id": employee_profile.id,
                "employee_name": employee_name,
                "dispute_id": dispute.id,
                "title": dispute.title,
                "review_id": review.id,
                "record_id": review.employment_record_id,
            },
        )

        if notification is None:
            logger.error(
                "Dispute #%s created but notification was not saved for employer %s "
                "(is_notification_enabled may be false).",
                dispute.id,
                employer_user.id,
            )

        return helper.SuccessResponse(DisputeSerializer(dispute).data)


class EmployeeDisputeListViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = DisputeSerializer
    permission_classes = [IsAuthenticated, IsEmployee]

    def get_queryset(self):
        return (
            Dispute.objects
            .filter(
                employee=self.request.user.employee_profile,
                dispute_type=Dispute.DisputeType.REVIEW,
            )
            .select_related("review", "review__company", "company", "company__owner_user")
            .order_by("-created_at")
        )
