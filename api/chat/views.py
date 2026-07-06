from django.contrib.auth import get_user_model
from django.db.models import OuterRef, Subquery, Q, Count, IntegerField
from django.db.models.functions import Coalesce
from rest_framework.permissions import IsAuthenticated

from api.chat.models import ChatMessage
from api.chat.serializers import ChatMessageSerializer, UserRecentChatSerializer
from api.core.mixin import GenericDotsViewSet, ListModelMixin, DestroyDotsModelMixin
from api.core.utils import DotsValidationError

User = get_user_model()


class ChatMessageViewSet(GenericDotsViewSet, ListModelMixin):
    serializer_class = UserRecentChatSerializer
    permission_classes = [IsAuthenticated]
    queryset = ChatMessage.objects.all()
    search_fields = ['email', 'username']

    def get_queryset(self):
        user = self.request.user

        latest_message_sub = Subquery(
            ChatMessage.objects.filter(
                Q(sender=user, receiver=OuterRef("id")) |
                Q(sender=OuterRef("id"), receiver=user)
            )
            .order_by("-created_at")
            .values("message")[:1]
        )

        latest_time_sub = Subquery(
            ChatMessage.objects.filter(
                Q(sender=user, receiver=OuterRef("id")) |
                Q(sender=OuterRef("id"), receiver=user)
            )
            .order_by("-created_at")
            .values("created_at")[:1]
        )

        # Fix: Use subquery for unread count to avoid multiplication
        unread_count_sub = Subquery(
            ChatMessage.objects.filter(
                sender=OuterRef("id"),
                receiver=user,
                is_read=False
            )
            .values('sender')  # Group by sender
            .annotate(count=Count('id'))
            .values('count')[:1],
            output_field=IntegerField()
        )

        return (
            User.objects.exclude(id=user.id)
            .select_related("employee_profile")
            .filter(
                Q(sent_messages__receiver=user) | Q(received_messages__sender=user)
            )
            .distinct()
            .annotate(
                latest_message=latest_message_sub,
                message_time=latest_time_sub,
                unread_count=Coalesce(unread_count_sub, 0)
            )
            .order_by("-message_time")
        )


class ChatHistoryView(GenericDotsViewSet, ListModelMixin, DestroyDotsModelMixin):
    serializer_class = ChatMessageSerializer
    queryset = ChatMessage.objects.all()
    permission_classes = [IsAuthenticated]
    pagination_class = None  # Disable pagination for chat history

    def get_queryset(self):
        user = self.request.user
        data = self.request.GET
        user_id = data.get("user_id")
        if not user_id:
            raise DotsValidationError(
                {"user_id": ["User id is required"]})
        if user_id == str(user.id):
            raise DotsValidationError({"user_id": ["Invalid User"]})
        try:
            User.objects.get(id=user_id)
        except User.DoesNotExist:

            raise DotsValidationError(
                {"user_id": ["user not found"]})
        queryset = self.queryset.filter(
            Q(sender=user, receiver_id=user_id) |
            Q(sender_id=user_id, receiver=user)
        ).select_related(
            "sender__employee_profile",
            "receiver__employee_profile",
        ).order_by('created_at')

        self.queryset.filter(
            sender_id=user_id,
            receiver=user,
            is_read=False
        ).update(is_read=True)
        return queryset


