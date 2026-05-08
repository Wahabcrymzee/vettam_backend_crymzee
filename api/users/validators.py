from django.core.exceptions import ValidationError


def validate_nigerian_mobile(value):
    """
    Validate Nigerian mobile numbers:
    - Must start with 0 and be 11 digits  (e.g. 08012345678)
    - Or start with +234 and be 13 chars  (e.g. +2348012345678)
    """
    if value:
        cleaned = value.strip()
        if cleaned.startswith("+234"):
            if len(cleaned) != 13 or not cleaned[1:].isdigit():
                raise ValidationError("Please enter a valid phone number.")
        elif cleaned.startswith("0"):
            if len(cleaned) != 11 or not cleaned.isdigit():
                raise ValidationError("Please enter a valid phone number.")
        else:
            raise ValidationError("Please enter a valid phone number.")