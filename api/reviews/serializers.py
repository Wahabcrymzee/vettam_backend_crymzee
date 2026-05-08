from rest_framework import serializers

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
