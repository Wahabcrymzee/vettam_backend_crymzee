from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.support.models import Feedback

User = get_user_model()


class ReturnUserSerializer(serializers.ModelSerializer):
    nin_number = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()
    has_bank_details = serializers.SerializerMethodField()
    has_feedbacked = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "phone_number",
            "role",
            "is_verified",
            "is_active",
            "created_at",
            "nin_number",
            "full_name",
            "profile_picture",
            "has_bank_details",
            "has_feedbacked",
        ]

    def get_nin_number(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.nin_number
        return None

    def get_full_name(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.full_name
        return None

    def get_profile_picture(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            pic = obj.employee_profile.profile_picture
            if pic:
                request = self.context.get("request")
                return request.build_absolute_uri(pic.url) if request else pic.url
        return None

    def get_has_bank_details(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return hasattr(obj.employee_profile, "bank_detail") and obj.employee_profile.bank_detail is not None
        return False

    def get_has_feedbacked(self, obj):
        return Feedback.objects.filter(user=obj).exists()


class UpdateProfilePictureSerializer(serializers.Serializer):
    profile_picture = serializers.ImageField(required=True)
