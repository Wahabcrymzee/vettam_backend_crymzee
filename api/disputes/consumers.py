from channels.db import database_sync_to_async
from channels.exceptions import DenyConnection
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth import get_user_model

from api.disputes.models import Dispute, DisputeMessage

User = get_user_model()


# ------------------------------------------------------------------ #
# DB helpers (all sync → must be wrapped)                             #
# ------------------------------------------------------------------ #

@database_sync_to_async
def get_user_details(user) -> dict:
    try:
        if hasattr(user, "admin_profile"):
            p = user.admin_profile
            return {
                "user_id": user.id,
                "role": "admin",
                "full_name": f"{p.first_name} {p.last_name}",
                "admin_role": p.admin_role,
            }
        if hasattr(user, "employee_profile"):
            p = user.employee_profile
            return {
                "user_id": user.id,
                "role": "employee",
                "full_name": p.full_name,
            }
        return {
            "user_id": user.id,
            "role": "employer",
            "full_name": user.email,
        }
    except Exception:
        return {"user_id": user.id, "role": "unknown", "full_name": user.email}


@database_sync_to_async
def get_dispute(dispute_id):
    try:
        return Dispute.objects.select_related(
            "employee", "employee__user", "company", "company__owner_user"
        ).get(id=dispute_id)
    except Dispute.DoesNotExist:
        return None


@database_sync_to_async
def save_dispute_message(dispute_id, sender_id, message_text, recipient_type):
    try:
        dispute = Dispute.objects.get(id=dispute_id)
        msg = DisputeMessage.objects.create(
            dispute=dispute,
            sender_id=sender_id,
            message=message_text,
            recipient_type=recipient_type,
        )
        return {"id": msg.id, "created_at": msg.created_at.isoformat()}
    except Exception:
        return None


@database_sync_to_async
def update_dispute_status(dispute_id):
    try:
        dispute = Dispute.objects.get(id=dispute_id)
        if dispute.status == Dispute.Status.OPEN:
            dispute.status = Dispute.Status.INVESTIGATING
            dispute.save(update_fields=["status", "updated_at"])
        return True
    except Exception:
        return False


@database_sync_to_async
def verify_employee_room_access(user, dispute):
    """Admin or the dispute's own employee."""
    try:
        if hasattr(user, "admin_profile") and user.admin_profile.is_active:
            return True
        if hasattr(user, "employee_profile"):
            return dispute.employee.user_id == user.id
        return False
    except Exception:
        return False


@database_sync_to_async
def verify_employer_room_access(user, dispute):
    """Admin or the company owner of this dispute."""
    try:
        if hasattr(user, "admin_profile") and user.admin_profile.is_active:
            return True
        if user.role == User.Role.EMPLOYER:
            return dispute.company.owner_user_id == user.id
        return False
    except Exception:
        return False


# ------------------------------------------------------------------ #
# Base consumer — shared logic                                         #
# ------------------------------------------------------------------ #

class _BaseDisputeChat(AsyncJsonWebsocketConsumer):
    recipient_type: str = None       # set by subclass
    access_checker = None            # coroutine set by subclass
    room_suffix: str = None          # "employee" or "employer"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispute_id = None
        self.room_group_name = None
        self.user = None
        self.user_details = None

    async def connect(self):
        self.user = self.scope["user"]

        if self.user.is_anonymous:
            raise DenyConnection({"detail": "Authentication required"})

        self.dispute_id = int(self.scope["url_route"]["kwargs"]["dispute_id"])

        dispute = await get_dispute(self.dispute_id)
        if not dispute:
            raise DenyConnection({"detail": f"Dispute {self.dispute_id} not found"})

        if not await self.access_checker(self.user, dispute):
            raise DenyConnection({"detail": "Access denied to this dispute"})

        self.user_details = await get_user_details(self.user)
        self.room_group_name = f"dispute_{self.dispute_id}_{self.room_suffix}"

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

        await self.channel_layer.group_send(
            self.room_group_name,
            {"type": "user_joined", "user_details": self.user_details},
        )

    async def disconnect(self, close_code):
        if self.room_group_name:
            await self.channel_layer.group_send(
                self.room_group_name,
                {"type": "user_left", "user_details": self.user_details},
            )
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive_json(self, content):
        message_text = content.get("message", "").strip()
        if not message_text:
            await self.send_json({"type": "error", "detail": "Message cannot be empty"})
            return

        dispute = await get_dispute(self.dispute_id)
        if dispute and dispute.status == Dispute.Status.RESOLVED:
            await self.send_json({"type": "error", "detail": "Cannot send messages to a resolved dispute"})
            return

        saved = await save_dispute_message(
            self.dispute_id, self.user.id, message_text, self.recipient_type
        )
        if not saved:
            await self.send_json({"type": "error", "detail": "Failed to save message"})
            return

        await update_dispute_status(self.dispute_id)

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message_id": saved["id"],
                "message": message_text,
                "sender": self.user_details,
                "timestamp": saved["created_at"],
            },
        )

    async def chat_message(self, event):
        await self.send_json({
            "type": "message",
            "id": event["message_id"],
            "message": event["message"],
            "sender": event["sender"],
            "timestamp": event["timestamp"],
        })

    async def user_joined(self, event):
        await self.send_json({"type": "user_joined", "user_details": event["user_details"]})

    async def user_left(self, event):
        await self.send_json({"type": "user_left", "user_details": event["user_details"]})


# ------------------------------------------------------------------ #
# Concrete consumers                                                   #
# ------------------------------------------------------------------ #

class DisputeAdminEmployeeChat(_BaseDisputeChat):
    """
    Shared room for admin ↔ employee conversation.
    URL: ws/disputes/{id}/employee/
    Both admin and the dispute's employee connect here.
    Messages stored with recipient_type=EMPLOYEE.
    """
    recipient_type = DisputeMessage.RecipientType.EMPLOYEE
    access_checker = staticmethod(verify_employee_room_access)
    room_suffix = "employee"


class DisputeAdminEmployerChat(_BaseDisputeChat):
    """
    Shared room for admin ↔ employer conversation.
    URL: ws/disputes/{id}/employer/
    Both admin and the company owner connect here.
    Messages stored with recipient_type=EMPLOYER.
    """
    recipient_type = DisputeMessage.RecipientType.EMPLOYER
    access_checker = staticmethod(verify_employer_room_access)
    room_suffix = "employer"
