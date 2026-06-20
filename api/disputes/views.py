from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone

from api.core.mixin import GenericDotsViewSet
from api.core import helper
from api.core.permission import IsAdmin
from api.disputes.models import Dispute
from api.notifications.models import Notification


class DisputeAdminViewSet(GenericDotsViewSet):
    """
    Admin ViewSet for managing disputes and creating notifications.
    Handles dispute responses and resolutions.
    """
    queryset = Dispute.objects.all()
    permission_classes = [IsAuthenticated, IsAdmin]
    
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsAdmin])
    def respond_to_dispute(self, request, pk=None):
        """Admin responds to a dispute"""
        dispute = self.get_object()
        
        response_text = request.data.get('response')
        if not response_text:
            return Response(
                {'error': 'response field is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Update dispute with admin response
        dispute.admin_response = response_text
        dispute.responded_by = request.user
        dispute.responded_at = timezone.now()
        dispute.save()
        
        # Create DISPUTE_RESPONDED notification for employee
        employee_user = dispute.employee.user
        
        Notification.objects.create(
            user=employee_user,
            title="Your Dispute Has Been Responded To",
            body=f"Admin has provided a response to your dispute: {dispute.subject}",
            notification_type=Notification.NotificationType.DISPUTE_RESPONDED,
            is_priority=True,
            ref_id=dispute.id,
            data={
                'dispute_id': dispute.id,
                'subject': dispute.subject,
                'admin_response': response_text[:100],
                'responded_by': f"{request.user.first_name} {request.user.last_name}"
            }
        )
        
        # Also notify employer
        Notification.objects.create(
            user=dispute.company.owner_user,
            title="Dispute Response Sent",
            body=f"You have responded to the dispute from {dispute.employee.full_name}",
            notification_type=Notification.NotificationType.DISPUTE_RESPONDED,
            is_priority=False,
            ref_id=dispute.id,
            data={
                'dispute_id': dispute.id,
                'employee_name': dispute.employee.full_name
            }
        )
        
        return helper.SuccessResponse('Dispute response recorded')
    
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsAdmin])
    def resolve_dispute(self, request, pk=None):
        """Admin resolves a dispute"""
        dispute = self.get_object()
        
        decision = request.data.get('decision')
        if not decision:
            return Response(
                {'error': 'decision field is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Update dispute status
        dispute.final_decision = decision
        dispute.status = 'resolved'
        dispute.resolved_at = timezone.now()
        dispute.resolved_by = request.user
        dispute.save()
        
        # Create DISPUTE_RESOLVED notification for employee
        employee_user = dispute.employee.user
        
        Notification.objects.create(
            user=employee_user,
            title="Your Dispute Has Been Resolved",
            body=f"Your dispute about '{dispute.subject}' has been resolved.",
            notification_type=Notification.NotificationType.DISPUTE_RESOLVED,
            is_priority=False,
            ref_id=dispute.id,
            data={
                'dispute_id': dispute.id,
                'subject': dispute.subject,
                'decision': decision,
                'resolved_date': timezone.now().isoformat()
            }
        )
        
        # Also notify employer
        Notification.objects.create(
            user=dispute.company.owner_user,
            title="Dispute Resolved",
            body=f"Dispute from {dispute.employee.full_name} has been resolved.",
            notification_type=Notification.NotificationType.DISPUTE_RESOLVED,
            is_priority=False,
            ref_id=dispute.id,
            data={
                'dispute_id': dispute.id,
                'employee_name': dispute.employee.full_name,
                'decision': decision
            }
        )
        
        return helper.SuccessResponse('Dispute resolved')
