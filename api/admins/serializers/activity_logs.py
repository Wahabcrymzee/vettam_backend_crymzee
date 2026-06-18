import re

from rest_framework import serializers

from api.admins.models import AdminActivityLog


class AdminActivityLogSerializer(serializers.ModelSerializer):
    admin_name = serializers.SerializerMethodField()
    admin_role = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    action_display = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        model = AdminActivityLog
        fields = [
            "id",
            "admin_name",
            "admin_role",
            "action",
            "action_display",
            "description",
            "ip_address",
            "metadata",
            "created_at",
        ]

    def get_admin_name(self, obj):
        if hasattr(obj.admin, "admin_profile"):
            return obj.admin.admin_profile.full_name
        return obj.admin.email

    def get_admin_role(self, obj):
        if hasattr(obj.admin, "admin_profile"):
            return obj.admin.admin_profile.admin_role
        return None

    def get_description(self, obj):
        # Hide object IDs from admin activity descriptions in API responses.
        return re.sub(r"\s*\(ID:\s*\d+\)", "", obj.description or "").strip()
