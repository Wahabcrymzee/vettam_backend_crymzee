from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet
from api.core.permission import IsEmployeeOrEmployer
from api.support.models import SupportTicket
from api.support.serializers import (
    CreateFeedbackSerializer,
    CreateSupportTicketSerializer,
    FeedbackSerializer,
    SupportTicketSerializer,
)


class SupportTicketViewSet(ListModelMixin, GenericDotsViewSet):
    serializer_class = SupportTicketSerializer
    serializer_create_class = CreateSupportTicketSerializer
    permission_classes = [IsAuthenticated, IsEmployeeOrEmployer]

    def get_queryset(self):
        return SupportTicket.objects.filter(user=self.request.user).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = serializer.save()
        return helper.SuccessResponse(SupportTicketSerializer(ticket).data)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return helper.SuccessResponse(self.paginator.get_paginated_response(serializer.data, json=True))
        serializer = self.get_serializer(queryset, many=True)
        return helper.SuccessResponse({"data": serializer.data})


class FeedbackViewSet(GenericDotsViewSet):
    serializer_class = FeedbackSerializer
    serializer_create_class = CreateFeedbackSerializer
    permission_classes = [IsAuthenticated, IsEmployeeOrEmployer]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer_create(data=request.data)
        serializer.is_valid(raise_exception=True)
        feedback = serializer.save()
        return helper.SuccessResponse(FeedbackSerializer(feedback).data)
