from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.support.models import Feedback, SupportTicket

User = get_user_model()


class CreateSupportTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = ("subject", "category", "priority", "description")

    def create(self, validated_data):
        return SupportTicket.objects.create(
            user=self.context["request"].user,
            **validated_data,
        )


class SupportTicketSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            "id",
            "subject",
            "category",
            "category_display",
            "priority",
            "priority_display",
            "description",
            "status",
            "status_display",
            "created_at",
            "updated_at",
        )


class CreateFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = ("rating", "category", "feedback")

    def create(self, validated_data):
        return Feedback.objects.create(
            user=self.context["request"].user,
            **validated_data,
        )


class FeedbackSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Feedback
        fields = (
            "id",
            "rating",
            "category",
            "category_display",
            "feedback",
            "created_at",
        )
