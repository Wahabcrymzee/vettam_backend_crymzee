from django.shortcuts import get_object_or_404
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone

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
        
        # Create DISPUTE_RAISED notification for employer
        employer_user = dispute.company.owner_user
        employee_name = f"{request.user.employee_profile.first_name} {request.user.employee_profile.last_name}"
        
        notify_user(
            user=employer_user,
            title=f"New Dispute: {dispute.subject}",
            body=f"Employee {employee_name} raised a dispute: {dispute.description[:100]}...",
            notification_type=Notification.NotificationType.DISPUTE_RAISED,
            is_priority=True,
            ref_id=dispute.id,
            data={
                "employee_id": request.user.employee_profile.id,
                "employee_name": employee_name,
                "dispute_id": dispute.id,
                "subject": dispute.subject,
                "review_id": review.id,
            },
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
