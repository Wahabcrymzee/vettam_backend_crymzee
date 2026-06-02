import re

from rest_framework import serializers


class PasswordValidator(object):
    @staticmethod
    def supported_chars(value):
        if not all(0x20 <= ord(c) <= 0x7E for c in value):
            raise serializers.ValidationError(
                "Password contains unsupported symbols. Please use only standard symbols."
            )
        return value

    @staticmethod
    def one_symbol(value):
        if not set(r"""!@#$%^&*()_+-={}[]|\:;"'<>,.?/~`.""").intersection(value):
            raise serializers.ValidationError(
                "Password must contain a symbol."
            )
        return value

    @staticmethod
    def lower_letter(value):
        if not any(char.islower() for char in value):
            raise serializers.ValidationError(
                "Password must contain a lowercase letter."
            )
        return value

    @staticmethod
    def upper_letter(value):
        if not any(char.isupper() for char in value):
            raise serializers.ValidationError(
                "Password must contain an uppercase letter."
            )
        return value

    @staticmethod
    def number(value):
        if not any(char.isdigit() for char in value):
            raise serializers.ValidationError(
                "Password must contain a numeral."
            )
        return value

    @staticmethod
    def length(value):
        if len(value) < 8:
            raise serializers.ValidationError(
                "Password must be at least 8 characters long."
            )
        return value


def validate_range(value):
    if len(value) < 2:
        raise serializers.ValidationError("Salary: From and To range both are required")

    if value[0] > value[1]:
        raise serializers.ValidationError("Salary: From should be lower than To")


def validate_length(text):
    text = re.sub(r"\s+", "", text)
    if len(text) > 75:
        raise serializers.ValidationError("Max len is 75")


def validate_nin(value):
    """Nigerian NIN: exactly 11 numeric digits."""
    if not re.match(r'^\d{11}$', value):
        raise serializers.ValidationError("Please enter a valid NIN.")
    return value


def validate_registration_number(value):
    """Company registration number: ASCII numeric digits only."""
    if not re.match(r"^[0-9]+$", value):
        raise serializers.ValidationError("Registration number can only contain numeric values.")
    return value


def validate_profile_picture(value):
    """Only JPG/PNG, max 5MB."""
    allowed_content_types = {'image/jpeg', 'image/png'}
    ext = value.name.rsplit('.', 1)[-1].lower() if value.name and '.' in value.name else ''
    allowed_extensions = {'jpg', 'jpeg', 'png'}
    if getattr(value, 'content_type', None) not in allowed_content_types or ext not in allowed_extensions:
        raise serializers.ValidationError("Only JPG, PNG files are allowed.")
    if value.size > 5 * 1024 * 1024:
        raise serializers.ValidationError("Image size must be less than 5MB.")
    return value
