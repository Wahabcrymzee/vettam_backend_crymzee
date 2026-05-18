import re

from django.core.exceptions import ValidationError

# E.164 international format: + followed by 7–15 digits (ITU-T recommendation)
_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")


def validate_international_mobile(value):
    """
    Validate international phone numbers in E.164 format.
    Examples: +2348012345678, +447911123456, +12025551234
    """
    if value:
        cleaned = value.strip()
        if not _E164_RE.match(cleaned):
            raise ValidationError(
                "Please enter a valid phone number in international format (e.g. +2348012345678)."
            )