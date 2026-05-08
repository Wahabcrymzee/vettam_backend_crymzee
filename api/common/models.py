from django.db import models
from django.utils.translation import gettext as _

from api.core.models import BaseModel, CharFieldSizes


class AuditLog(BaseModel):
    user = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=CharFieldSizes.MEDIUM)
    module = models.CharField(max_length=CharFieldSizes.MEDIUM)
    object_id = models.PositiveIntegerField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} | {self.action} | {self.module}"
