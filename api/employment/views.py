from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployee, HasPlanFeature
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
    
    def list(self, request, *args, **kwargs):
        """
        List employment history for the authenticated employee.
        Only available if the company's subscription has 'employment_history_tracking' feature.
        """
        employee = request.user.employee_profile
        if not employee:
            return Response(
                {"detail": "No employee profile associated with this user."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Get the first active employment record to check subscription access
        employment = EmploymentRecord.objects.filter(
            employee=employee,
            status=EmploymentRecord.Status.ACTIVE
        ).first()
        
        if not employment or not employment.company:
            return Response(
                {"detail": "No active employment record found."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check if company's subscription has the required feature
        subscription = getattr(employment.company, 'subscription', None)
        if not subscription or not subscription.has_access('employment_history_tracking'):
            return Response(
                {
                    "detail": "Employment history tracking is not available in your current plan.",
                    "feature": "employment_history_tracking",
                    "available_in_plans": ["Professional", "Enterprise"]
                },
                status=status.HTTP_403_FORBIDDEN
            )
        
        return super().list(request, *args, **kwargs)

