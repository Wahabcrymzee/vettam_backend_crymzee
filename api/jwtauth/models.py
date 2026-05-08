from django.contrib.auth import get_user_model
from django.db import models

from api.core.models import BaseModel, CharFieldSizes
from api.core.otp_helper import get_otp_verified_token

User = get_user_model()


class OTP(BaseModel):
    code = models.CharField(max_length=4)
    identifier = models.CharField(max_length=255)
    verification_token = models.CharField(max_length=CharFieldSizes.XXX_LARGE)
    timeout = models.DateTimeField()
    type = models.CharField(max_length=CharFieldSizes.MEDIUM)
    used = models.BooleanField(default=False)
    role = models.CharField(max_length=CharFieldSizes.SMALL, choices=User.Role.choices, null=True, blank=True)
    token_used = models.BooleanField(default=False)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if not self.verification_token:
            self.verification_token = get_otp_verified_token(otp=self.code, email=self.identifier)

    def __str__(self):
        return self.identifier
