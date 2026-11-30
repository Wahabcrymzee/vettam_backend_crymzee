from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.utils import DotsValidationError
from api.admins.permissions import IsAdminUser, CanManageDisputes
from api.admins.serializers.disputes import (
    AdminDisputeListSerializer,
    AdminDisputeDetailSerializer,
    AdminDisputeUpdateSerializer,
    AdminDisputeResolveSerializer,
    AdminDisputeMessageSerializer,
    AdminCreateDisputeMessageSerializer,
    AdminDisputeStatsSerializer,
)
from api.disputes.models import Dispute, DisputeMessage
from api.admins.models import AdminActivityLog
from api.admins.activity import log_activity


class AdminDisputeViewSet(ListModelMixin, RetrieveModelMixin, GenericDotsViewSet):
    """
    Admin Dispute Management.
    
    GET /api/admin/disputes/ - List disputes with filters
    GET /api/admin/disputes/<id>/ - Get dispute details
    PATCH /api/admin/disputes/<id>/ - Update dispute status/priority
    POST /api/admin/disputes/<id>/resolve/ - Resolve dispute
    PATCH /api/admin/disputes/<id>/urgent/ - Mark as urgent
    GET /api/admin/disputes/stats/ - Get dispute statistics
    
    WebSocket Endpoints:
    WS /ws/disputes/<dispute_id>/employee/ - Real-time chat with employee
    WS /ws/disputes/<dispute_id>/employer/ - Real-time chat with employer
    """
    serializer_class = AdminDisputeListSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        """Return disputes queryset with proper relationships"""
        return Dispute.objects.select_related(
            "employee", "employee__user", "company", "company__owner_user",
            "review", "employment_record", "resolved_by", "resolved_by__admin_profile"
        ).prefetch_related("messages").order_by("-created_at")

    def list(self, request, *args, **kwargs):
        """List disputes with filtering and search"""
        queryset = self.filter_queryset(self.get_queryset())
        
        # Apply filters
        queryset = self._apply_filters(queryset, request)
        
        # Pagination
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(
                self.paginator.get_paginated_response(serializer.data, json=True)
            )
        
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    def retrieve(self, request, pk=None):
        """Get detailed dispute information"""
        dispute = get_object_or_404(
            self.get_queryset(),
            pk=pk
        )
        serializer = AdminDisputeDetailSerializer(dispute)
        return helper.SuccessResponse(serializer.data)

    def partial_update(self, request, pk=None):
        """Update dispute status and priority"""
        dispute = get_object_or_404(Dispute, pk=pk)
        if dispute.status == Dispute.Status.WITHDRAWN:
            raise DotsValidationError({
                "detail": ["This dispute was withdrawn because the employee closed their account. It is read-only."]
            })

        # Check if dispute is already resolved
        if dispute.status == Dispute.Status.RESOLVED:
            raise DotsValidationError({
                "detail": ["Cannot modify a resolved dispute."]
            })
        
        serializer = AdminDisputeUpdateSerializer(
            dispute, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        updated_dispute = serializer.save()

        log_activity(
            request.user,
            AdminActivityLog.Action.DISPUTE_UPDATED,
            f"Updated dispute '{updated_dispute.title}' (ID: {updated_dispute.id})",
            request=request,
            metadata={"dispute_id": updated_dispute.id, "changes": request.data},
        )

        # Return updated dispute details
        detail_serializer = AdminDisputeDetailSerializer(updated_dispute)
        return helper.SuccessResponse({
            "message": f"Dispute '{updated_dispute.title}' updated successfully.",
            "dispute": detail_serializer.data
        })

    @action(detail=False, methods=["GET"])
    def stats(self, request):
        """Get dispute management statistics"""
        # Basic counts
        total_disputes = Dispute.objects.count()
        total_open_disputes = Dispute.objects.filter(status=Dispute.Status.OPEN).count()
        total_investigating_disputes = Dispute.objects.filter(status=Dispute.Status.INVESTIGATING).count()
        total_resolved_disputes = Dispute.objects.filter(status=Dispute.Status.RESOLVED).count()
        total_rejected_disputes = Dispute.objects.filter(status=Dispute.Status.REJECTED).count()
        
        # Urgent disputes
        total_urgent_disputes = Dispute.objects.filter(status=Dispute.Status.URGENT).count()
        
        # Disputes this month
        now = timezone.now()
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        disputes_this_month = Dispute.objects.filter(created_at__gte=start_of_month).count()
        
        # Resolution rate
        if total_disputes > 0:
            resolution_rate = round((total_resolved_disputes / total_disputes) * 100, 2)
        else:
            resolution_rate = 0.0
        
        stats_data = {
            "total_disputes": total_disputes,
            "total_open_disputes": total_open_disputes,
            "total_urgent_disputes": total_urgent_disputes,
            "total_investigating_disputes": total_investigating_disputes,
            "total_resolved_disputes": total_resolved_disputes,
            "total_rejected_disputes": total_rejected_disputes,
            "disputes_this_month": disputes_this_month,
            "resolution_rate": resolution_rate,
        }
        
        serializer = AdminDisputeStatsSerializer(stats_data)
        return helper.SuccessResponse(serializer.data)

    @action(detail=True, methods=["POST"])
    def resolve(self, request, pk=None):
        """Resolve a dispute with final decision"""
        dispute = get_object_or_404(Dispute, pk=pk)
        if dispute.status == Dispute.Status.WITHDRAWN:
            raise DotsValidationError({
                "detail": ["This dispute was withdrawn because the employee closed their account. It is read-only."]
            })

        # Check if already resolved
        if dispute.status == Dispute.Status.RESOLVED:
            return helper.SuccessResponse({
                "message": f"Dispute '{dispute.title}' is already resolved."
            })
        
        serializer = AdminDisputeResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Resolve the dispute
        resolved_dispute = serializer.save(dispute=dispute, resolved_by=request.user)

        log_activity(
            request.user,
            AdminActivityLog.Action.DISPUTE_RESOLVED,
            f"Resolved dispute '{resolved_dispute.title}' (ID: {resolved_dispute.id})",
            request=request,
            metadata={"dispute_id": resolved_dispute.id},
        )

        # Return resolved dispute details
        detail_serializer = AdminDisputeDetailSerializer(resolved_dispute)
        return helper.SuccessResponse({
            "message": f"Dispute '{resolved_dispute.title}' resolved successfully.",
            "dispute": detail_serializer.data
        })

    @action(detail=True, methods=["PATCH"])
    def urgent(self, request, pk=None):
        """Mark dispute as urgent"""
        dispute = get_object_or_404(Dispute, pk=pk)
        if dispute.status == Dispute.Status.WITHDRAWN:
            raise DotsValidationError({
                "detail": ["This dispute was withdrawn because the employee closed their account. It is read-only."]
            })

        if dispute.status == Dispute.Status.RESOLVED:
            raise DotsValidationError({
                "detail": ["Cannot mark a resolved dispute as urgent."]
            })

        if dispute.status == Dispute.Status.URGENT:
            return helper.SuccessResponse({
                "message": f"Dispute '{dispute.title}' is already marked as urgent."
            })

        dispute.status = Dispute.Status.URGENT
        dispute.save(update_fields=['status', 'updated_at'])

        log_activity(
            request.user,
            AdminActivityLog.Action.DISPUTE_MARKED_URGENT,
            f"Marked dispute '{dispute.title}' (ID: {dispute.id}) as urgent",
            request=request,
            metadata={"dispute_id": dispute.id},
        )

        detail_serializer = AdminDisputeDetailSerializer(dispute)
        return helper.SuccessResponse({
            "message": f"Dispute '{dispute.title}' marked as urgent successfully.",
            "dispute": detail_serializer.data
        })

    @action(detail=False, methods=["GET"])
    def closed(self, request):
        """Get closed disputes (resolved/rejected)"""
        closed_disputes = self.get_queryset().filter(
            status__in=[Dispute.Status.RESOLVED, Dispute.Status.REJECTED, Dispute.Status.WITHDRAWN]
        )
        
        # Apply filters to closed disputes
        closed_disputes = self._apply_filters(closed_disputes, request, closed_only=True)
        
        # Pagination
        page = self.paginate_queryset(closed_disputes)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(
                self.paginator.get_paginated_response(serializer.data, json=True)
            )
        
        serializer = self.get_serializer(closed_disputes, many=True)
        return helper.SuccessResponse({"data": serializer.data})

    def _apply_filters(self, queryset, request, closed_only=False):
        """Apply various filters to the dispute queryset"""
        # Status filter (if not closed_only view)
        if not closed_only:
            status = request.query_params.get("status")
            if status:
                queryset = queryset.filter(status=status)
        
        # Priority filter
        priority = request.query_params.get("priority")
        if priority:
            queryset = queryset.filter(priority=priority)
        
        # Dispute type filter
        dispute_type = request.query_params.get("dispute_type")
        if dispute_type:
            queryset = queryset.filter(dispute_type=dispute_type)
        
        # Employee name filter
        employee_name = request.query_params.get("employee_name")
        if employee_name:
            queryset = queryset.filter(
                Q(employee__first_name__icontains=employee_name) |
                Q(employee__last_name__icontains=employee_name)
            )
        
        # Company name filter
        company_name = request.query_params.get("company_name")
        if company_name:
            queryset = queryset.filter(company__company_name__icontains=company_name)
        
        # Title filter
        title = request.query_params.get("title")
        if title:
            queryset = queryset.filter(title__icontains=title)
        
        # Urgent filter
        urgent = request.query_params.get("urgent")
        if urgent and urgent.lower() in ["true", "1", "yes"]:
            queryset = queryset.filter(status=Dispute.Status.URGENT)
        
        # Date range filters
        created_from = request.query_params.get("created_from")
        if created_from:
            try:
                from datetime import datetime
                date_obj = datetime.strptime(created_from, "%Y-%m-%d")
                queryset = queryset.filter(created_at__date__gte=date_obj.date())
            except ValueError:
                pass  # Invalid date format, skip filter
        
        created_to = request.query_params.get("created_to")
        if created_to:
            try:
                from datetime import datetime
                date_obj = datetime.strptime(created_to, "%Y-%m-%d")
                queryset = queryset.filter(created_at__date__lte=date_obj.date())
            except ValueError:
                pass  # Invalid date format, skip filter
        
        return queryset


class AdminDisputeMessageViewSet(GenericDotsViewSet):
    """
    Admin Dispute Message Management (REST API).

    Note: For real-time messaging, use WebSocket endpoints instead:
    - WS /ws/disputes/<dispute_id>/employee/ - Real-time chat with employee
    - WS /ws/disputes/<dispute_id>/employer/ - Real-time chat with employer

    REST API Endpoints (for message history):
    GET /api/admin/disputes/<dispute_id>/messages/ - Get dispute messages
        Optional query param `recipient_type` = employee|employer to get
        only the messages for that conversation thread.
    POST /api/admin/disputes/<dispute_id>/messages/ - Send message to dispute
        Requires `recipient_type` = employee|employer to indicate which
        conversation thread the message belongs to.

    The REST API is useful for retrieving message history,
    while WebSocket is used for real-time communication.
    """
    serializer_class = AdminDisputeMessageSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        dispute_id = self.kwargs.get('dispute_pk')
        queryset = DisputeMessage.objects.filter(
            dispute_id=dispute_id
        ).select_related(
            "sender", "sender__admin_profile", "sender__employee_profile",
            "dispute__employee__user", "dispute__company__owner_user",
        ).order_by("created_at")

        recipient_type = self.request.query_params.get('recipient_type')
        if recipient_type in DisputeMessage.RecipientType.values:
            queryset = queryset.filter(recipient_type=recipient_type)

        return queryset

    def list(self, request, dispute_pk=None):
        """Get all messages for a dispute"""
        # Verify dispute exists and user has access
        dispute = get_object_or_404(Dispute, pk=dispute_pk)

        queryset = self.get_queryset()
        serializer = self.get_serializer(queryset, many=True, context={'request': request})

        return helper.SuccessResponse({
            "dispute": {
                "id": dispute.id,
                "title": dispute.title,
                "status": dispute.status,
                "status_display": dispute.get_status_display(),
            },
            "messages": serializer.data,
            "messages_count": queryset.count()
        })

    def create(self, request, dispute_pk=None):
        """Send a message to the dispute"""
        # Verify dispute exists
        dispute = get_object_or_404(Dispute, pk=dispute_pk)
        if dispute.status == Dispute.Status.WITHDRAWN:
            raise DotsValidationError({
                "detail": ["This dispute was withdrawn because the employee closed their account. It is read-only."]
            })

        # Check if dispute is resolved
        if dispute.status == Dispute.Status.RESOLVED:
            raise DotsValidationError({
                "detail": ["Cannot send messages to a resolved dispute."]
            })
        
        serializer = AdminCreateDisputeMessageSerializer(
            data=request.data,
            context={
                'dispute': dispute,
                'sender': request.user,
                'request': request
            }
        )
        serializer.is_valid(raise_exception=True)
        message = serializer.save()
        
        # Update dispute status to investigating if it was open
        if dispute.status == Dispute.Status.OPEN:
            dispute.status = Dispute.Status.INVESTIGATING
            dispute.save(update_fields=['status', 'updated_at'])
        
        log_activity(
            request.user,
            AdminActivityLog.Action.DISPUTE_MESSAGE_SENT,
            f"Sent message on dispute '{dispute.title}' (ID: {dispute.id})",
            request=request,
            metadata={"dispute_id": dispute.id, "recipient_type": message.recipient_type},
        )

        # Return created message
        response_serializer = AdminDisputeMessageSerializer(
            message, context={'request': request}
        )
        return helper.SuccessResponse({
            "message": "Message sent successfully.",
            "dispute_message": response_serializer.data
        })