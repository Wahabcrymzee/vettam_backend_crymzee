# Create your models here.
from django.contrib.auth import get_user_model
from django.db import models

from api.core.models import CreatedAtModel

User = get_user_model()


class ChatMessage(CreatedAtModel):
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_messages")
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_messages")
    message = models.TextField()
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"from {self.sender.email}"
