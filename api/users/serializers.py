from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class ReturnUserSerializer(serializers.ModelSerializer):
    nin_number = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "phone_number", "role", "is_verified", "is_active", "created_at", "nin_number"]

    def get_nin_number(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.nin_number
        return None
