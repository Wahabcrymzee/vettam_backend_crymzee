from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.chat.models import ChatMessage

User = get_user_model()


class ReturnChatUserSerializer(serializers.ModelSerializer):
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'first_name', 'last_name', 'full_name', 'email', 'role', 'profile_picture']

    def get_first_name(self, obj):
        try:
            return obj.employee_profile.first_name
        except Exception:
            return None

    def get_last_name(self, obj):
        try:
            return obj.employee_profile.last_name
        except Exception:
            return None

    def get_full_name(self, obj):
        try:
            return obj.employee_profile.full_name
        except Exception:
            return obj.email

    def get_profile_picture(self, obj):
        try:
            pic = obj.employee_profile.profile_picture
            if not pic:
                return None
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(pic.url)
            return pic.url
        except Exception:
            return None


class ChatMessageSerializer(serializers.ModelSerializer):
    sender = ReturnChatUserSerializer()
    receiver = ReturnChatUserSerializer()

    class Meta:
        model = ChatMessage
        exclude = []


class UserRecentChatSerializer(serializers.ModelSerializer):
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()
    latest_message = serializers.CharField(read_only=True)
    message_time = serializers.DateTimeField(read_only=True)
    unread_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = [
            'id',
            'first_name',
            'last_name',
            'full_name',
            'email',
            'role',
            'profile_picture',
            'latest_message',
            'message_time',
            'unread_count',
        ]

    def get_first_name(self, obj):
        try:
            return obj.employee_profile.first_name
        except Exception:
            return None

    def get_last_name(self, obj):
        try:
            return obj.employee_profile.last_name
        except Exception:
            return None

    def get_full_name(self, obj):
        try:
            return obj.employee_profile.full_name
        except Exception:
            return obj.email

    def get_profile_picture(self, obj):
        try:
            pic = obj.employee_profile.profile_picture
            if not pic:
                return None
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(pic.url)
            return pic.url
        except Exception:
            return None

