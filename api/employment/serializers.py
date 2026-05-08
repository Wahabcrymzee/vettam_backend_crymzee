from django.db.models import Avg
from rest_framework import serializers

from api.employment.models import EmploymentRecord


class WorkHistoryCompanySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    company_name = serializers.CharField()
    city = serializers.CharField()
    country = serializers.CharField()


class WorkHistorySerializer(serializers.ModelSerializer):
    company = WorkHistoryCompanySerializer(read_only=True)
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    average_rating = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    class Meta:
        model = EmploymentRecord
        fields = (
            "id",
            "company",
            "department",
            "designation",
            "employment_type",
            "employment_type_display",
            "start_date",
            "end_date",
            "status",
            "status_display",
            "average_rating",
            "reviews",
        )

    def get_average_rating(self, obj):
        result = obj.reviews.filter(is_visible=True).aggregate(avg=Avg("rating"))
        avg = result.get("avg")
        return round(avg, 2) if avg is not None else None

    def get_reviews(self, obj):
        from api.reviews.serializers import PerformanceReviewSerializer
        qs = obj.reviews.filter(is_visible=True).order_by("-created_at")
        return PerformanceReviewSerializer(qs, many=True).data
