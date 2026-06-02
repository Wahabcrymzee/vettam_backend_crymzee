import json
from datetime import datetime
from channels.db import database_sync_to_async
from channels.exceptions import DenyConnection
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth import get_user_model
from django.conf import settings
from api.chat.models import ChatMessage

User = get_user_model()


# ------------------- VettamHR Profile Helpers -------------------

@database_sync_to_async
def get_user_name_details(user) -> dict:
    """Return chat-safe sender name fields."""
    try:
        profile = user.employee_profile
        return {
            "first_name": profile.first_name,
            "last_name": profile.last_name,
            "full_name": profile.full_name,
        }
    except Exception:
        return {
            "first_name": None,
            "last_name": None,
            "full_name": user.email,
        }


@database_sync_to_async
def get_user_profile_picture_url(user, request=None) -> str | None:
    """Return absolute URL of profile picture from employee_profile, or None."""
    try:
        pic = user.employee_profile.profile_picture
        if not pic:
            return None
        base = getattr(settings, "BASE_URL", "").rstrip("/")
        return f"{base}{pic.url}"
    except Exception:
        return None


@database_sync_to_async
def get_user_by_id(user_id):
    return User.objects.filter(id=user_id).first()


@database_sync_to_async
def save_chat_message(sender, receiver, message):
    chat = ChatMessage(sender=sender, receiver=receiver, message=message)
    chat.save()
    return chat.id


@database_sync_to_async
def mark_messages_as_read(sender, receiver):
    """Mark all unread messages from sender → receiver as read."""
    ChatMessage.objects.filter(
        sender=sender, receiver=receiver, is_read=False
    ).update(is_read=True)


# ------------------- Presence Tracker -------------------

ROOM_PRESENCE = {}


def add_user_to_room(user_id: int, room: str):
    if room not in ROOM_PRESENCE:
        ROOM_PRESENCE[room] = set()
    ROOM_PRESENCE[room].add(user_id)


def remove_user_from_room(user_id: int, room: str):
    if room in ROOM_PRESENCE:
        ROOM_PRESENCE[room].discard(user_id)
        if not ROOM_PRESENCE[room]:
            del ROOM_PRESENCE[room]


def is_user_in_room(user_id: int, room: str) -> bool:
    return room in ROOM_PRESENCE and user_id in ROOM_PRESENCE[room]


# ------------------- Chat Consumer -------------------

class Chat(AsyncJsonWebsocketConsumer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.other_id = None
        self.room_group_name = None
        self.user_group_name = None

    async def connect(self):
        user = self.scope["user"]

        if user.is_anonymous:
            raise DenyConnection({"user": ["Anonymous users not allowed"]})

        other_user_id = int(self.scope["url_route"]["kwargs"]["id"])
        other_user = await get_user_by_id(other_user_id)
        if not other_user or user.id == other_user_id:
            raise DenyConnection({"user": [f"Invalid user id {other_user_id}"]})

        self.scope["other_user"] = other_user
        self.other_id = other_user_id

        my_id = user.id
        if my_id > other_user_id:
            self.room_name = f"{my_id}-{other_user_id}"
        else:
            self.room_name = f"{other_user_id}-{my_id}"
        self.room_group_name = f"chat_{self.room_name}"

        # Join groups
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        self.user_group_name = f"user_{user.id}"
        await self.channel_layer.group_add(self.user_group_name, self.channel_name)

        # Track presence
        add_user_to_room(user.id, self.room_group_name)

        await self.accept()

    async def disconnect(self, close_code):
        user = self.scope["user"]

        if self.room_group_name:
            await self.channel_layer.group_discard(
                self.room_group_name, self.channel_name
            )
            remove_user_from_room(user.id, self.room_group_name)

        if self.user_group_name:
            await self.channel_layer.group_discard(
                self.user_group_name, self.channel_name
            )

    async def receive(self, text_data):
        try:
            data = json.loads(text_data) if isinstance(text_data, str) else text_data
            message = data.get("message")
            if not message:
                return

            sender = self.scope["user"]
            receiver = self.scope["other_user"]

            # Save the message
            await save_chat_message(sender, receiver, message)

            # Resolve display fields from VettamHR employee_profile
            sender_names = await get_user_name_details(sender)
            profile_pic_url = await get_user_profile_picture_url(sender)

            # Mark as read + send read receipt if receiver is online in same room
            if is_user_in_room(receiver.id, self.room_group_name):
                await mark_messages_as_read(sender, receiver)

                await self.channel_layer.group_send(
                    f"user_{sender.id}",
                    {
                        "type": "read_receipt",
                        "reader_id": receiver.id,
                        "chat_with": sender.id,
                        "datetime": str(datetime.now()),
                    },
                )

            # Always broadcast to chat room
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "send_msg",
                    "message": message,
                    "sender": sender_names["full_name"],
                    "sender_first_name": sender_names["first_name"],
                    "sender_last_name": sender_names["last_name"],
                    "sender_id": sender.id,
                    "datetime": str(datetime.now()),
                    "profile_picture": profile_pic_url,
                },
            )

            # Send direct only if receiver is NOT in the room (avoids duplicates)
            if not is_user_in_room(receiver.id, self.room_group_name):
                await self.channel_layer.group_send(
                    f"user_{receiver.id}",
                    {
                        "type": "send_direct_message",
                        "sender_id": sender.id,
                        "sender": sender_names["full_name"],
                        "sender_first_name": sender_names["first_name"],
                        "sender_last_name": sender_names["last_name"],
                        "message": message,
                        "datetime": str(datetime.now()),
                        "profile_picture": profile_pic_url,
                    },
                )

        except Exception as e:
            await self.send(text_data=json.dumps({"error": str(e)}))

    async def send_msg(self, event):
        """Broadcast chat message to room."""
        await self.send(text_data=json.dumps({
            "message": event["message"],
            "sender": event["sender"],
            "sender_first_name": event["sender_first_name"],
            "sender_last_name": event["sender_last_name"],
            "sender_id": event["sender_id"],
            "datetime": event["datetime"],
            "profile_picture": event["profile_picture"],
        }))

    async def send_direct_message(self, event):
        """Send direct message to receiver (only if they are not in the chat room)."""
        await self.send(text_data=json.dumps({
            "type": "direct_message",
            "sender_id": event["sender_id"],
            "sender": event["sender"],
            "sender_first_name": event["sender_first_name"],
            "sender_last_name": event["sender_last_name"],
            "message": event["message"],
            "datetime": event["datetime"],
            "profile_picture": event["profile_picture"],
        }))

    async def read_receipt(self, event):
        """Notify sender that messages were read."""
        await self.send(text_data=json.dumps({
            "type": "read_receipt",
            "reader_id": event["reader_id"],
            "chat_with": event["chat_with"],
            "datetime": event["datetime"],
        }))
