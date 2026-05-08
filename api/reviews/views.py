from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated

from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployee
from api.reviews.models import PerformanceReview
from api.reviews.serializers import PerformanceReviewSerializer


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
