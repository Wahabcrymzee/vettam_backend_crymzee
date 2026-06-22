from rest_framework import serializers

from api.support.models import TicketRemark


class AdminTicketRemarkSerializer(serializers.ModelSerializer):
    """Serializer for support ticket remarks"""
    admin_name = serializers.CharField(source="admin.get_full_name", read_only=True)
    admin_email = serializers.EmailField(source="admin.email", read_only=True)

    class Meta:
        model = TicketRemark
        fields = ("id", "admin_name", "admin_email", "remark", "created_at")
        read_only_fields = ("id", "created_at")
