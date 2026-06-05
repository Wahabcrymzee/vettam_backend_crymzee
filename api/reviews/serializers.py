from rest_framework import serializers

from api.disputes.models import Dispute
from api.reviews.models import PerformanceReview


class ReviewerSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()


class PerformanceReviewSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    reviewer = ReviewerSerializer(read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    date = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = PerformanceReview
        fields = (
            "id",
            "date",
            "rating",
            "title",
            "feedback_text",
            "category",
            "category_display",
            "company_name",
            "reviewer",
        )


# ---------------------------------------------------------------------------
# Dispute serializers
# ---------------------------------------------------------------------------

class _DisputeReviewSerializer(serializers.Serializer):
    """Minimal review snapshot embedded inside a dispute."""
    id = serializers.IntegerField()
    rating = serializers.IntegerField()
    feedback_text = serializers.CharField()
    company_name = serializers.CharField(source="company.company_name")
    date = serializers.DateTimeField(source="created_at")


class RaiseDisputeSerializer(serializers.Serializer):
    reason = serializers.CharField()

    def validate(self, attrs):
        review = self.context["review"]
        employee = self.context["request"].user.employee_profile
        if review.employee != employee:
            raise serializers.ValidationError(
                {"review": ["You can only dispute your own reviews."]}
            )
        if Dispute.objects.filter(
            review=review, status=Dispute.Status.OPEN
        ).exists():
            raise serializers.ValidationError(
                {"review": ["A dispute is already open for this review."]}
            )
        return attrs

    def save(self, **kwargs):
        review = self.context["review"]
        dispute = Dispute.objects.create(
            review=review,
            employee=self.context["request"].user.employee_profile,
            company=review.company,
            dispute_type=Dispute.DisputeType.REVIEW,
            title="Review Dispute",
            reason=self.validated_data["reason"],
            status=Dispute.Status.OPEN,
        )
        review.is_visible = False
        review.save(update_fields=["is_visible"])
        return dispute


class DisputeSerializer(serializers.ModelSerializer):
    employer_id = serializers.IntegerField(source="company.owner_user_id", read_only=True)
    review = _DisputeReviewSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Dispute
        fields = (
            "id",
            "employer_id",
            "review",
            "reason",
            "status",
            "status_display",
            "final_decision",
            "created_at",
        )
