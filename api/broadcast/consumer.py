import json
from datetime import datetime
from asgiref.sync import sync_to_async
from channels.exceptions import DenyConnection
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from api.chat.consumers import get_user_name_details, get_user_profile_picture_url


class BroadcastConsumer(AsyncWebsocketConsumer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user_id = None
        self.user = None
        self.user_group_name = None

    async def connect(self):
        self.user = await self.get_user()
        if self.user is None or self.user.is_anonymous:
            raise DenyConnection("Authentication required")

        self.user_id = self.user.id
        self.user_group_name = f"user_{self.user_id}"

        # Join only the user’s own group
        await self.channel_layer.group_add(self.user_group_name, self.channel_name)
        await self.accept()

    async def get_user(self):
        try:
            token = self.scope["query_string"].decode().split("=")[1]
            valid_data = JWTAuthentication().get_validated_token(token)
            user = await sync_to_async(JWTAuthentication().get_user)(valid_data)
            return user
        except (InvalidToken, TokenError, IndexError, KeyError):
            return AnonymousUser()

    async def receive(self, text_data):
        """
        Send message to a specific receiver.
        Expecting payload like:
        {
            "receiver_id": 123,
            "message": "Hello!"
        }
        """
        try:
            data = json.loads(text_data)
            receiver_id = data.get("receiver_id")
            message = data.get("message")

            if not receiver_id or not message:
                await self.send(json.dumps({"error": "receiver_id and message required"}))
                return

            sender_names = await get_user_name_details(self.user)
            profile_pic_url = await get_user_profile_picture_url(self.user)

            # Send only to receiver’s group
            await self.channel_layer.group_send(
                f"user_{receiver_id}",
                {
                    "type": "send_direct_message",
                    "sender_id": self.user_id,
                    "sender": sender_names["full_name"],
                    "sender_first_name": sender_names["first_name"],
                    "sender_last_name": sender_names["last_name"],
                    "message": message,
                    "datetime": str(datetime.now()),
                    "profile_picture": profile_pic_url,
                },
            )

        except Exception as e:
            await self.send(json.dumps({"error": str(e)}))

    async def force_logout(self, event):
        """The account was closed: tell the client and drop the connection."""
        await self.send(json.dumps({"type": "force_logout", "reason": "account_closed"}))
        await self.close()

    async def send_direct_message(self, event):
        """Handler for direct messages (receiver side)."""
        await self.send(json.dumps(event))

    async def disconnect(self, close_code):
        if self.user_group_name:
            await self.channel_layer.group_discard(
                self.user_group_name, self.channel_name
            )
