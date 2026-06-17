import json
from datetime import datetime
from channels.db import database_sync_to_async
from channels.exceptions import DenyConnection
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth import get_user_model
from django.conf import settings
from api.disputes.models import Dispute, DisputeMessage

User = get_user_model()


# ------------------- Dispute Helpers -------------------

@database_sync_to_async
def get_user_details(user) -> dict:
    """Return user details based on their role"""
    try:
        if hasattr(user, 'admin_profile'):
            admin_profile = user.admin_profile
            return {
                "user_id": user.id,
                "role": "admin",
                "first_name": admin_profile.first_name,
                "last_name": admin_profile.last_name,
                "full_name": f"{admin_profile.first_name} {admin_profile.last_name}",
                "admin_role": admin_profile.admin_role,
            }
        elif hasattr(user, 'employee_profile'):
            employee_profile = user.employee_profile
            return {
                "user_id": user.id,
                "role": "employee",
                "first_name": employee_profile.first_name,
                "last_name": employee_profile.last_name,
                "full_name": employee_profile.full_name,
            }
        else:
            return {
                "user_id": user.id,
                "role": "employer",
                "first_name": user.username,
                "last_name": "",
                "full_name": user.email,
            }
    except Exception as e:
        return {
            "user_id": user.id,
            "role": "unknown",
            "first_name": user.username,
            "last_name": "",
            "full_name": user.email,
        }


@database_sync_to_async
def get_dispute(dispute_id):
    """Get dispute and validate it exists"""
    try:
        return Dispute.objects.select_related(
            "employee", "employee__user", "company", "company__owner_user"
        ).get(id=dispute_id)
    except Dispute.DoesNotExist:
        return None


@database_sync_to_async
def save_dispute_message(dispute_id, sender_id, message_text, recipient_type):
    """Save message to DisputeMessage table"""
    try:
        dispute = Dispute.objects.get(id=dispute_id)
        message = DisputeMessage.objects.create(
            dispute=dispute,
            sender_id=sender_id,
            message=message_text,
            recipient_type=recipient_type,
        )
        return {
            "id": message.id,
            "created_at": message.created_at.isoformat(),
        }
    except Exception as e:
        return None


@database_sync_to_async
def update_dispute_status(dispute_id):
    """Update dispute status from open to investigating"""
    try:
        dispute = Dispute.objects.get(id=dispute_id)
        if dispute.status == Dispute.Status.OPEN:
            dispute.status = Dispute.Status.INVESTIGATING
            dispute.save(update_fields=['status', 'updated_at'])
        return True
    except Exception as e:
        return False


@database_sync_to_async
def verify_access(user, dispute):
    """Verify if user has access to this dispute"""
    # Admin users always have access
    if hasattr(user, 'admin_profile') and user.admin_profile.is_active:
        return True

    # Employee can only access if it's their dispute
    if hasattr(user, 'employee_profile'):
        return dispute.employee.user_id == user.id

    # Employer can only access if it's their company's dispute
    if user.role == User.Role.EMPLOYER:
        return dispute.company.owner_user_id == user.id

    return False


@database_sync_to_async
def verify_is_dispute_employee(user, dispute):
    """Check if user is the specific employee on this dispute. Returns (ok, reason)."""
    try:
        if not hasattr(user, 'employee_profile'):
            return False, "no_employee_profile"
        if dispute.employee.user_id != user.id:
            return False, f"dispute_employee_mismatch:dispute_employee_user_id={dispute.employee.user_id},token_user_id={user.id}"
        return True, None
    except Exception as e:
        return False, str(e)


@database_sync_to_async
def verify_is_dispute_employer(user, dispute):
    """Check if user is the company owner for this dispute."""
    try:
        return user.role == User.Role.EMPLOYER and dispute.company.owner_user_id == user.id
    except Exception:
        return False


# ===============================================
# ADMIN TO EMPLOYEE/EMPLOYER CONSUMERS
# ===============================================

class DisputeAdminEmployeeChat(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for admin-employee chat in disputes.
    Room name: dispute_{dispute_id}_employee
    Admin and employees connect here to communicate.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispute_id = None
        self.room_group_name = None
        self.user = None
        self.user_details = None

    async def connect(self):
        """Handle WebSocket connection"""
        self.user = self.scope["user"]

        if self.user.is_anonymous:
            raise DenyConnection({"detail": "Authentication required"})

        self.dispute_id = int(self.scope["url_route"]["kwargs"]["dispute_id"])

        dispute = await get_dispute(self.dispute_id)
        if not dispute:
            raise DenyConnection({"detail": f"Dispute {self.dispute_id} not found"})

        has_access = await verify_access(self.user, dispute)
        if not has_access:
            raise DenyConnection({"detail": "Access denied to this dispute"})

        self.user_details = await get_user_details(self.user)
        self.room_group_name = f"dispute_{self.dispute_id}_employee"

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "user_joined",
                "user_details": self.user_details,
            }
        )

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if self.room_group_name:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "user_left",
                    "user_details": self.user_details,
                }
            )

            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive_json(self, content):
        """Handle incoming WebSocket message"""
        message_text = content.get("message", "").strip()

        if not message_text:
            await self.send_json({
                "type": "error",
                "detail": "Message cannot be empty"
            })
            return

        dispute = await get_dispute(self.dispute_id)
        if dispute and dispute.status == Dispute.Status.RESOLVED:
            await self.send_json({
                "type": "error",
                "detail": "Cannot send messages to a resolved dispute"
            })
            return

        saved_msg = await save_dispute_message(
            self.dispute_id,
            self.user.id,
            message_text,
            DisputeMessage.RecipientType.EMPLOYEE,
        )

        if not saved_msg:
            await self.send_json({
                "type": "error",
                "detail": "Failed to save message"
            })
            return

        await update_dispute_status(self.dispute_id)

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message_id": saved_msg["id"],
                "message": message_text,
                "sender": self.user_details,
                "timestamp": saved_msg["created_at"],
            }
        )

    async def chat_message(self, event):
        """Send chat message to WebSocket"""
        await self.send_json({
            "type": "message",
            "id": event["message_id"],
            "message": event["message"],
            "sender": event["sender"],
            "timestamp": event["timestamp"],
        })

    async def user_joined(self, event):
        """Notify that a user joined the room"""
        await self.send_json({
            "type": "user_joined",
            "user_details": event["user_details"],
        })

    async def user_left(self, event):
        """Notify that a user left the room"""
        await self.send_json({
            "type": "user_left",
            "user_details": event["user_details"],
        })


class DisputeAdminEmployerChat(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for admin-employer chat in disputes.
    Room name: dispute_{dispute_id}_employer
    Admin and employers connect here to communicate.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispute_id = None
        self.room_group_name = None
        self.user = None
        self.user_details = None

    async def connect(self):
        """Handle WebSocket connection"""
        self.user = self.scope["user"]

        if self.user.is_anonymous:
            raise DenyConnection({"detail": "Authentication required"})

        self.dispute_id = int(self.scope["url_route"]["kwargs"]["dispute_id"])

        dispute = await get_dispute(self.dispute_id)
        if not dispute:
            raise DenyConnection({"detail": f"Dispute {self.dispute_id} not found"})

        has_access = await verify_access(self.user, dispute)
        if not has_access:
            raise DenyConnection({"detail": "Access denied to this dispute"})

        self.user_details = await get_user_details(self.user)
        self.room_group_name = f"dispute_{self.dispute_id}_employer"

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "user_joined",
                "user_details": self.user_details,
            }
        )

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if self.room_group_name:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "user_left",
                    "user_details": self.user_details,
                }
            )

            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive_json(self, content):
        """Handle incoming WebSocket message"""
        message_text = content.get("message", "").strip()

        if not message_text:
            await self.send_json({
                "type": "error",
                "detail": "Message cannot be empty"
            })
            return

        dispute = await get_dispute(self.dispute_id)
        if dispute and dispute.status == Dispute.Status.RESOLVED:
            await self.send_json({
                "type": "error",
                "detail": "Cannot send messages to a resolved dispute"
            })
            return

        saved_msg = await save_dispute_message(
            self.dispute_id,
            self.user.id,
            message_text,
            DisputeMessage.RecipientType.EMPLOYER,
        )

        if not saved_msg:
            await self.send_json({
                "type": "error",
                "detail": "Failed to save message"
            })
            return

        await update_dispute_status(self.dispute_id)

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message_id": saved_msg["id"],
                "message": message_text,
                "sender": self.user_details,
                "timestamp": saved_msg["created_at"],
            }
        )

    async def chat_message(self, event):
        """Send chat message to WebSocket"""
        await self.send_json({
            "type": "message",
            "id": event["message_id"],
            "message": event["message"],
            "sender": event["sender"],
            "timestamp": event["timestamp"],
        })

    async def user_joined(self, event):
        """Notify that a user joined the room"""
        await self.send_json({
            "type": "user_joined",
            "user_details": event["user_details"],
        })

    async def user_left(self, event):
        """Notify that a user left the room"""
        await self.send_json({
            "type": "user_left",
            "user_details": event["user_details"],
        })


# ===============================================
# EMPLOYEE/EMPLOYER TO ADMIN CONSUMERS
# ===============================================

class DisputeEmployeeAdminChat(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for employee to admin communication.
    Employee connects to communicate with admin about their dispute.
    Room name: dispute_{dispute_id}_employee_to_admin
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispute_id = None
        self.room_group_name = None
        self.user = None
        self.user_details = None

    async def connect(self):
        """Handle WebSocket connection"""
        self.user = self.scope["user"]

        if self.user.is_anonymous:
            raise DenyConnection({"detail": "Authentication required"})

        self.dispute_id = int(self.scope["url_route"]["kwargs"]["dispute_id"])

        dispute = await get_dispute(self.dispute_id)
        if not dispute:
            raise DenyConnection({"detail": f"Dispute {self.dispute_id} not found"})

        is_employee, reason = await verify_is_dispute_employee(self.user, dispute)
        if not is_employee:
            import logging
            logging.getLogger(__name__).warning(
                "DisputeEmployeeAdminChat access denied: user_id=%s dispute_id=%s reason=%s",
                self.user.id, self.dispute_id, reason,
            )
            raise DenyConnection({"detail": f"Access denied: {reason}"})

        self.user_details = await get_user_details(self.user)
        self.room_group_name = f"dispute_{self.dispute_id}_employee_to_admin"

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "user_joined",
                "user_details": self.user_details,
            }
        )

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if self.room_group_name:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "user_left",
                    "user_details": self.user_details,
                }
            )

            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive_json(self, content):
        """Handle incoming WebSocket message from employee"""
        message_text = content.get("message", "").strip()

        if not message_text:
            await self.send_json({
                "type": "error",
                "detail": "Message cannot be empty"
            })
            return

        dispute = await get_dispute(self.dispute_id)
        if dispute and dispute.status == Dispute.Status.RESOLVED:
            await self.send_json({
                "type": "error",
                "detail": "Cannot send messages to a resolved dispute"
            })
            return

        saved_msg = await save_dispute_message(
            self.dispute_id,
            self.user.id,
            message_text,
            DisputeMessage.RecipientType.EMPLOYEE,
        )

        if not saved_msg:
            await self.send_json({
                "type": "error",
                "detail": "Failed to save message"
            })
            return

        await update_dispute_status(self.dispute_id)

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message_id": saved_msg["id"],
                "message": message_text,
                "sender": self.user_details,
                "timestamp": saved_msg["created_at"],
            }
        )

    async def chat_message(self, event):
        """Send chat message to WebSocket"""
        await self.send_json({
            "type": "message",
            "id": event["message_id"],
            "message": event["message"],
            "sender": event["sender"],
            "timestamp": event["timestamp"],
        })

    async def user_joined(self, event):
        """Notify that a user joined the room"""
        await self.send_json({
            "type": "user_joined",
            "user_details": event["user_details"],
        })

    async def user_left(self, event):
        """Notify that a user left the room"""
        await self.send_json({
            "type": "user_left",
            "user_details": event["user_details"],
        })


class DisputeEmployerAdminChat(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for employer to admin communication.
    Employer connects to communicate with admin about a dispute.
    Room name: dispute_{dispute_id}_employer_to_admin
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dispute_id = None
        self.room_group_name = None
        self.user = None
        self.user_details = None

    async def connect(self):
        """Handle WebSocket connection"""
        self.user = self.scope["user"]

        if self.user.is_anonymous:
            raise DenyConnection({"detail": "Authentication required"})

        self.dispute_id = int(self.scope["url_route"]["kwargs"]["dispute_id"])

        dispute = await get_dispute(self.dispute_id)
        if not dispute:
            raise DenyConnection({"detail": f"Dispute {self.dispute_id} not found"})

        is_employer = await verify_is_dispute_employer(self.user, dispute)
        if not is_employer:
            raise DenyConnection({"detail": "Only the dispute employer can access this channel"})

        self.user_details = await get_user_details(self.user)
        self.room_group_name = f"dispute_{self.dispute_id}_employer_to_admin"

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "user_joined",
                "user_details": self.user_details,
            }
        )

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection"""
        if self.room_group_name:
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "user_left",
                    "user_details": self.user_details,
                }
            )

            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

    async def receive_json(self, content):
        """Handle incoming WebSocket message from employer"""
        message_text = content.get("message", "").strip()

        if not message_text:
            await self.send_json({
                "type": "error",
                "detail": "Message cannot be empty"
            })
            return

        dispute = await get_dispute(self.dispute_id)
        if dispute and dispute.status == Dispute.Status.RESOLVED:
            await self.send_json({
                "type": "error",
                "detail": "Cannot send messages to a resolved dispute"
            })
            return

        saved_msg = await save_dispute_message(
            self.dispute_id,
            self.user.id,
            message_text,
            DisputeMessage.RecipientType.EMPLOYER,
        )

        if not saved_msg:
            await self.send_json({
                "type": "error",
                "detail": "Failed to save message"
            })
            return

        await update_dispute_status(self.dispute_id)

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "message_id": saved_msg["id"],
                "message": message_text,
                "sender": self.user_details,
                "timestamp": saved_msg["created_at"],
            }
        )

    async def chat_message(self, event):
        """Send chat message to WebSocket"""
        await self.send_json({
            "type": "message",
            "id": event["message_id"],
            "message": event["message"],
            "sender": event["sender"],
            "timestamp": event["timestamp"],
        })

    async def user_joined(self, event):
        """Notify that a user joined the room"""
        await self.send_json({
            "type": "user_joined",
            "user_details": event["user_details"],
        })

    async def user_left(self, event):
        """Notify that a user left the room"""
        await self.send_json({
            "type": "user_left",
            "user_details": event["user_details"],
        })
