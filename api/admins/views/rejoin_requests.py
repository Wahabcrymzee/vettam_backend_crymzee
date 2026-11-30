from django.shortcuts import get_object_or_404
from rest_framework.mixins import ListModelMixin

from api.admins.activity import log_activity
from api.admins.models import AdminActivityLog
from api.admins.permissions import IsAdminOrSuperAdmin
from api.admins.serializers.rejoin_requests import (
    AdminRejectRejoinRequestSerializer,
    AdminRejoinRequestDetailSerializer,
    AdminRejoinRequestListSerializer,
)
from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.employees.models import EmployeeRejoinRequest
from api.employees.services import account_lifecycle


class AdminRejoinRequestViewSet(ListModelMixin, GenericDotsViewSet):
    """
    Review requests from people rejoining with the NIN of a closed account.

    GET  /api/admin/rejoin-requests/?status=pending&search=
    GET  /api/admin/rejoin-requests/<id>/
    POST /api/admin/rejoin-requests/<id>/approve/
    POST /api/admin/rejoin-requests/<id>/reject/   {"reason": "..."}
    """
    serializer_class = AdminRejoinRequestListSerializer
    permission_classes = [IsAdminOrSuperAdmin]

    def get_queryset(self):
        queryset = EmployeeRejoinRequest.objects.select_related(
            "employee", "employee__user", "reviewed_by"
        ).order_by("-created_at", "-id")
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            from django.db.models import Q

            queryset = queryset.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(employee__nin_number__icontains=search)
            )
        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    def retrieve(self, request, pk=None):
        rejoin_request = get_object_or_404(self.get_queryset(), pk=pk)
        serializer = AdminRejoinRequestDetailSerializer(rejoin_request, context={"request": request})
        return helper.SuccessResponse(serializer.data)

    def approve(self, request, pk=None):
        get_object_or_404(EmployeeRejoinRequest, pk=pk)
        rejoin_request = account_lifecycle.approve_rejoin_request(request_id=pk, admin_user=request.user)
        log_activity(
            request.user,
            AdminActivityLog.Action.REJOIN_APPROVED,
            f"Approved rejoin request #{rejoin_request.id} for employee ID {rejoin_request.employee_id}",
            request=request,
            metadata={"rejoin_request_id": rejoin_request.id, "employee_id": rejoin_request.employee_id},
        )
        return helper.SuccessResponse({
            "message": "Rejoin request approved. The employee can now log in.",
            "request": AdminRejoinRequestDetailSerializer(rejoin_request, context={"request": request}).data,
        })

    def reject(self, request, pk=None):
        get_object_or_404(EmployeeRejoinRequest, pk=pk)
        serializer = AdminRejectRejoinRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rejoin_request = account_lifecycle.reject_rejoin_request(
            request_id=pk,
            admin_user=request.user,
            reason=serializer.validated_data["reason"],
        )
        log_activity(
            request.user,
            AdminActivityLog.Action.REJOIN_REJECTED,
            f"Rejected rejoin request #{rejoin_request.id} for employee ID {rejoin_request.employee_id}",
            request=request,
            metadata={
                "rejoin_request_id": rejoin_request.id,
                "employee_id": rejoin_request.employee_id,
                "reason": rejoin_request.rejection_reason,
            },
        )
        return helper.SuccessResponse({
            "message": "Rejoin request rejected. The applicant has been notified by email.",
            "request": AdminRejoinRequestDetailSerializer(rejoin_request, context={"request": request}).data,
        })
