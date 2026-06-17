from rest_framework.mixins import ListModelMixin

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.admins.models import AdminActivityLog
from api.admins.permissions import IsAdminOrSuperAdmin
from api.admins.serializers.activity_logs import AdminActivityLogSerializer


class AdminActivityLogViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Activity Logs — visible to Admin and Super Admin only (not Dispute Manager).

    GET /api/admin/activity-logs/
        Query params:
          - action        : filter by action type (e.g. dispute_resolved)
          - admin_id      : filter by a specific admin user ID
          - date_from     : YYYY-MM-DD  lower bound on created_at
          - date_to       : YYYY-MM-DD  upper bound on created_at
    """
    serializer_class = AdminActivityLogSerializer
    permission_classes = [IsAdminOrSuperAdmin]

    def get_queryset(self):
        return AdminActivityLog.objects.select_related(
            "admin", "admin__admin_profile"
        ).order_by("-created_at")

    def list(self, request):
        queryset = self.get_queryset()

        action = request.query_params.get("action")
        if action:
            queryset = queryset.filter(action=action)

        admin_id = request.query_params.get("admin_id")
        if admin_id:
            queryset = queryset.filter(admin_id=admin_id)

        date_from = request.query_params.get("date_from")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)

        date_to = request.query_params.get("date_to")
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(
                self.paginator.get_paginated_response(serializer.data, json=True)
            )

        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})
