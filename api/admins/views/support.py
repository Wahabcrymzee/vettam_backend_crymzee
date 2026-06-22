from django.db import models
from django.utils import timezone
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend, FilterSet
from django_filters import CharFilter

from api.admins.permissions import IsAdminUser
from api.admins.activity import log_activity
from api.admins.models import AdminActivityLog
from api.support.models import SupportTicket, TicketRemark
from api.support.serializers import (
    AdminSupportTicketDetailSerializer,
    AdminSupportTicketListSerializer,
    CloseTicketSerializer,
)


class SupportTicketFilterSet(FilterSet):
    """Custom FilterSet for support tickets with proper role filtering"""
    user_role = CharFilter(field_name='user__role', lookup_expr='exact')

    class Meta:
        model = SupportTicket
        fields = ['status', 'category', 'priority', 'user_role']


class AdminSupportTicketViewSet(viewsets.ModelViewSet):
    """
    ViewSet for admin support ticket management.
    Allows admins to view, filter, and manage support tickets.
    """
    permission_classes = [IsAdminUser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = SupportTicketFilterSet
    search_fields = ['subject', 'description', 'user__email', 'user__first_name', 'user__last_name']
    ordering_fields = ['created_at', 'priority', 'updated_at']
    ordering = ['-created_at']

    def get_queryset(self):
        """All admins can see all tickets"""
        return SupportTicket.objects.select_related('user').prefetch_related('remarks').all()

    def get_serializer_class(self):
        if self.action == 'list':
            return AdminSupportTicketListSerializer
        elif self.action == 'close':
            return CloseTicketSerializer
        return AdminSupportTicketDetailSerializer

    def list(self, request, *args, **kwargs):
        """
        List all support tickets with filtering, searching, and pagination.
        
        Query Parameters:
        - status: open, in_progress, resolved, closed
        - category: ticket category
        - priority: high, medium, low
        - search: search in subject, description, or email
        - ordering: created_at, priority, updated_at
        """
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        """Get detailed ticket information with all remarks"""
        return super().retrieve(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        """
        Update ticket status.
        
        Allowed status transitions: open → in_progress → resolved → closed
        
        Request body:
        {
            "status": "in_progress"
        }
        """
        ticket = self.get_object()

        # Only allow status updates
        if 'status' not in request.data:
            return Response(
                {"error": "Only status field can be updated"},
                status=status.HTTP_400_BAD_REQUEST
            )

        new_status = request.data['status']
        old_status = ticket.status

        # Validate status value
        valid_statuses = [choice[0] for choice in SupportTicket.Status.choices]
        if new_status not in valid_statuses:
            return Response(
                {"error": f"Invalid status. Valid options: {', '.join(valid_statuses)}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        ticket.status = new_status
        ticket.save()

        # Log activity
        log_activity(
            admin_user=request.user,
            action=AdminActivityLog.Action.TICKET_UPDATED,
            description=f"Updated ticket '{ticket.subject}' status from '{old_status}' to '{new_status}'",
            request=request,
            metadata={"ticket_id": ticket.id, "old_status": old_status, "new_status": new_status}
        )

        return Response(
            AdminSupportTicketDetailSerializer(ticket).data,
            status=status.HTTP_200_OK
        )

    @action(detail=True, methods=['post'])
    def close(self, request, pk=None):
        """
        Close a ticket with remarks.
        
        Request body:
        {
            "remarks": "Issue resolved. Customer confirmed fix works."
        }
        """
        ticket = self.get_object()

        if ticket.status == SupportTicket.Status.CLOSED:
            return Response(
                {"error": "Ticket is already closed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        remarks_text = serializer.validated_data['remarks']

        # Create remark record
        TicketRemark.objects.create(
            ticket=ticket,
            admin=request.user,
            remark=remarks_text
        )

        # Update ticket status
        old_status = ticket.status
        ticket.status = SupportTicket.Status.CLOSED
        ticket.closed_at = timezone.now()
        ticket.resolved_by = request.user
        ticket.save()

        # Log activity
        log_activity(
            admin_user=request.user,
            action=AdminActivityLog.Action.TICKET_RESOLVED,
            description=f"Closed ticket '{ticket.subject}' with remarks: {remarks_text[:100]}...",
            request=request,
            metadata={
                "ticket_id": ticket.id,
                "old_status": old_status,
                "remarks": remarks_text
            }
        )

        return Response({
            "message": "Ticket closed successfully",
            "data": AdminSupportTicketDetailSerializer(ticket).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        Get support ticket statistics.
        
        Response includes:
        - Total count
        - Count by status
        - Count by priority
        - Count by category
        """
        queryset = self.get_queryset()

        stats = {
            "total": queryset.count(),
            "by_status": {
                "open": queryset.filter(status=SupportTicket.Status.OPEN).count(),
                "in_progress": queryset.filter(status=SupportTicket.Status.IN_PROGRESS).count(),
                "resolved": queryset.filter(status=SupportTicket.Status.RESOLVED).count(),
                "closed": queryset.filter(status=SupportTicket.Status.CLOSED).count(),
            },
            "by_priority": {
                "high": queryset.filter(priority=SupportTicket.Priority.HIGH).count(),
                "medium": queryset.filter(priority=SupportTicket.Priority.MEDIUM).count(),
                "low": queryset.filter(priority=SupportTicket.Priority.LOW).count(),
            },
            "by_category": dict(
                queryset.values('category').annotate(count=models.Count('id'))
                .values_list('category', 'count')
            )
        }

        return Response(stats, status=status.HTTP_200_OK)

