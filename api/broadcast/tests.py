"""
Tests for WebSocket broadcast direct messaging (ws/broadcast/).
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.tokens import RefreshToken

from api.broadcast.consumer import BroadcastConsumer

User = get_user_model()

IN_MEMORY_CHANNEL_LAYERS = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
}


@override_settings(CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS)
class BroadcastConsumerTests(TransactionTestCase):
    def setUp(self):
        self.sender = User.objects.create_user(
            username="sender@example.com_employer",
            email="sender@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.receiver = User.objects.create_user(
            username="receiver@example.com_employer",
            email="receiver@example.com",
            password="password123",
            role=User.Role.EMPLOYER,
        )
        self.sender_token = str(RefreshToken.for_user(self.sender).access_token)
        self.receiver_token = str(RefreshToken.for_user(self.receiver).access_token)

    async def _run_direct_message_test(self):
        sender_comm = WebsocketCommunicator(
            BroadcastConsumer.as_asgi(),
            f"/ws/broadcast/?token={self.sender_token}",
        )
        receiver_comm = WebsocketCommunicator(
            BroadcastConsumer.as_asgi(),
            f"/ws/broadcast/?token={self.receiver_token}",
        )

        connected, _ = await sender_comm.connect()
        self.assertTrue(connected)
        connected, _ = await receiver_comm.connect()
        self.assertTrue(connected)

        await sender_comm.send_json_to(
            {
                "receiver_id": self.receiver.id,
                "message": "Hello via broadcast",
            }
        )

        response = await receiver_comm.receive_json_from()
        self.assertEqual(response["type"], "send_direct_message")
        self.assertEqual(response["sender_id"], self.sender.id)
        self.assertEqual(response["message"], "Hello via broadcast")

        await sender_comm.disconnect()
        await receiver_comm.disconnect()

    def test_receiver_gets_direct_message(self):
        async_to_sync(self._run_direct_message_test)()

    def test_unauthenticated_connection_rejected(self):
        async_to_sync(self._run_unauthenticated_test)()

    async def _run_unauthenticated_test(self):
        comm = WebsocketCommunicator(
            BroadcastConsumer.as_asgi(),
            "/ws/broadcast/",
        )
        connected, _ = await comm.connect()
        self.assertFalse(connected)

    def test_missing_fields_returns_error(self):
        async_to_sync(self._run_missing_fields_test)()

    async def _run_missing_fields_test(self):
        comm = WebsocketCommunicator(
            BroadcastConsumer.as_asgi(),
            f"/ws/broadcast/?token={self.sender_token}",
        )
        connected, _ = await comm.connect()
        self.assertTrue(connected)

        await comm.send_json_to({"message": "no receiver_id"})
        response = await comm.receive_json_from()
        self.assertIn("error", response)

        await comm.disconnect()

    def test_channel_layer_group_membership(self):
        """Sender joins user_{id} group on connect."""
        async_to_sync(self._run_group_membership_test)()

    async def _run_group_membership_test(self):
        comm = WebsocketCommunicator(
            BroadcastConsumer.as_asgi(),
            f"/ws/broadcast/?token={self.receiver_token}",
        )
        connected, _ = await comm.connect()
        self.assertTrue(connected)

        channel_layer = get_channel_layer()
        await channel_layer.group_send(
            f"user_{self.receiver.id}",
            {
                "type": "send_direct_message",
                "sender_id": 0,
                "sender": "System",
                "sender_first_name": None,
                "sender_last_name": None,
                "message": "Injected test message",
                "datetime": "2026-01-01",
                "profile_picture": None,
            },
        )

        response = await comm.receive_json_from()
        self.assertEqual(response["message"], "Injected test message")

        await comm.disconnect()
