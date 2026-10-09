from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.employees.models import EmployeeProfile
from api.support.models import Feedback

User = get_user_model()


class ReturnUserSerializer(serializers.ModelSerializer):
    nin_number = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()
    has_bank_details = serializers.SerializerMethodField()
    has_feedbacked = serializers.SerializerMethodField()
    subscription = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "phone_number",
            "role",
            "is_verified",
            "is_active",
            "created_at",
            "nin_number",
            "full_name",
            "first_name",
            "last_name",
            "profile",
            "profile_picture",
            "has_bank_details",
            "has_feedbacked",
            "subscription",
        ]

    def get_nin_number(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.nin_number
        return None

    def get_full_name(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.full_name
        return None

    def get_first_name(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.first_name
        return None

    def get_last_name(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return obj.employee_profile.last_name
        return None

    def get_profile(self, obj):
        if obj.role != User.Role.EMPLOYEE:
            return None
        employee_profile = getattr(obj, "employee_profile", None)
        if employee_profile is None:
            return None
        return EmployeeProfileSerializer(employee_profile).data

    def get_profile_picture(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            pic = obj.employee_profile.profile_picture
            if pic:
                request = self.context.get("request")
                return request.build_absolute_uri(pic.url) if request else pic.url
        return None

    def get_has_bank_details(self, obj):
        if obj.role == User.Role.EMPLOYEE and hasattr(obj, "employee_profile"):
            return hasattr(obj.employee_profile, "bank_detail") and obj.employee_profile.bank_detail is not None
        return False

    def get_has_feedbacked(self, obj):
        return Feedback.objects.filter(user=obj).exists()
    
    def get_subscription(self, obj):
        """Get current subscription if user is an employer"""
        if obj.role == User.Role.EMPLOYER:
            company = obj.companies.first()
            if not company or not hasattr(company, 'subscription'):
                return None

            subscription = company.subscription
            plan = subscription.plan
            return {
                'id': subscription.id,
                'plan_name': plan.name if plan else None,
                'plan_type': plan.plan_type if plan else None,
                'billing_interval': plan.billing_interval if plan else None,
                'max_employees': plan.max_employees if plan else None,
                'status': subscription.status,
                'is_trial': subscription.is_trial,
                'is_user_before_trialed': getattr(subscription, 'is_user_before_trialed', False),
                'trial_started_at': subscription.trial_started_at,
                'trial_ends_at': subscription.trial_ends_at,
                'trial_days_remaining': subscription.trial_days_remaining(),
                'start_date': subscription.start_date,
                'end_date': subscription.end_date,
                'next_payment_date': subscription.next_payment_date,
                'next_billing_date': subscription.next_billing_date,
            }
        return None


class EmployeeProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeProfile
        fields = ["first_name", "last_name", "designation", "industry"]
        extra_kwargs = {
            "first_name": {"required": False},
            "last_name": {"required": False},
            "designation": {"required": False},
            "industry": {"required": False},
        }


class UpdateMeSerializer(serializers.Serializer):
    profile = EmployeeProfileSerializer(required=False)
    profile_picture = serializers.ImageField(required=False)

    def update(self, instance, validated_data):
        employee_profile = instance.employee_profile
        profile_data = validated_data.pop("profile", {})
        update_fields = []

        for field, value in profile_data.items():
            setattr(employee_profile, field, value)
            update_fields.append(field)

        if "profile_picture" in validated_data:
            employee_profile.profile_picture = validated_data["profile_picture"]
            update_fields.append("profile_picture")

        if update_fields:
            employee_profile.save(update_fields=update_fields)
        return instance


class UpdateProfilePictureSerializer(serializers.Serializer):
    profile_picture = serializers.ImageField(required=True)
