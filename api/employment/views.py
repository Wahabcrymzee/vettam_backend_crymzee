from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated

from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployee
from api.employment.models import EmploymentRecord
from api.employment.serializers import WorkHistorySerializer


class WorkHistoryViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = WorkHistorySerializer
    permission_classes = [IsAuthenticated, IsEmployee]

    def get_queryset(self):
        return (
            EmploymentRecord.objects.filter(
                employee=self.request.user.employee_profile
            )
            .select_related("company")
            .prefetch_related("reviews__reviewer", "reviews__company")
            .order_by("-start_date", "-id")
        )
