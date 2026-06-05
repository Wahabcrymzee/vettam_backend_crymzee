from django.shortcuts import get_object_or_404
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated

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
