from django.contrib.auth import get_user_model
from rest_framework import serializers

from api.support.models import Feedback

User = get_user_model()


class ReturnUserSerializer(serializers.ModelSerializer):
    nin_number = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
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


class UpdateProfilePictureSerializer(serializers.Serializer):
    profile_picture = serializers.ImageField(required=True)
