from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers

from api.disputes.models import Dispute, DisputeMessage
from api.reviews.models import PerformanceReview
from api.employees.models import EmployeeProfile
from api.companies.models import Company


class AdminDisputeListSerializer(serializers.ModelSerializer):
    """Serializer for listing disputes in admin panel"""
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    employee_first_name = serializers.CharField(source="employee.first_name", read_only=True)
    employee_last_name = serializers.CharField(source="employee.last_name", read_only=True)
    company_name = serializers.CharField(source="company.company_name", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    dispute_type_display = serializers.CharField(source="get_dispute_type_display", read_only=True)
    resolved_by_name = serializers.SerializerMethodField()
    messages_count = serializers.SerializerMethodField()
    is_urgent = serializers.SerializerMethodField()
    
    class Meta:
        model = Dispute
        fields = [
            "id",
            "title",
            "dispute_type",
            "dispute_type_display",
            "status",
            "status_display",
            "priority",
            "priority_display",
            "reason",
            "employee_name",
            "employee_first_name",
            "employee_last_name",
            "company_name",
            "resolved_by_name",
            "resolved_at",
            "messages_count",
            "is_urgent",
            "created_at",
            "updated_at",
        ]
    
    def get_resolved_by_name(self, obj):
        """Get name of admin who resolved the dispute"""
        if obj.resolved_by:
            if hasattr(obj.resolved_by, 'admin_profile'):
                admin_profile = obj.resolved_by.admin_profile
                return f"{admin_profile.first_name} {admin_profile.last_name}"
            return obj.resolved_by.username
        return None
    
    def get_messages_count(self, obj):
        """Get total number of messages in the dispute"""
        return obj.messages.count()
    
    def get_is_urgent(self, obj):
        """Check if dispute is urgent (high priority)"""
        return obj.priority == Dispute.Priority.HIGH


class AdminDisputeDetailSerializer(serializers.ModelSerializer):
    """Serializer for detailed dispute view in admin panel"""
    employee_details = serializers.SerializerMethodField()
    company_details = serializers.SerializerMethodField()
    review_details = serializers.SerializerMethodField()
    employment_record_details = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    priority_display = serializers.CharField(source="get_priority_display", read_only=True)
    dispute_type_display = serializers.CharField(source="get_dispute_type_display", read_only=True)
    resolved_by_details = serializers.SerializerMethodField()
    messages_count = serializers.SerializerMethodField()
    is_urgent = serializers.SerializerMethodField()
    
    class Meta:
        model = Dispute
        fields = [
            "id",
            "title",
            "dispute_type",
            "dispute_type_display",
            "status",
            "status_display",
            "priority",
            "priority_display",
            "reason",
            "final_decision",
            "employee_details",
            "company_details",
            "review_details",
            "employment_record_details",
            "resolved_by_details",
            "resolved_at",
            "messages_count",
            "is_urgent",
            "created_at",
            "updated_at",
        ]
    
    def get_employee_details(self, obj):
        """Get comprehensive employee information"""
        employee = obj.employee
        return {
            "id": employee.id,
            "user_id": employee.user_id,
            "first_name": employee.first_name,
            "last_name": employee.last_name,
            "full_name": employee.full_name,
            "email": employee.user.email,
            "phone_number": employee.user.phone_number,
            "designation": employee.designation,
            "industry": employee.industry,
        }
    
    def get_company_details(self, obj):
        """Get comprehensive company information"""
        company = obj.company
        return {
            "id": company.id,
            "company_name": company.company_name,
            "business_email": company.business_email,
            "phone_number": company.phone_number,
            "address": company.address,
            "city": company.city,
            "state": company.state,
            "country": company.country,
            "owner_name": f"{company.owner_user.username}" if company.owner_user else None,
        }
    
    def get_review_details(self, obj):
        """Get performance review details if dispute is about review"""
        if obj.review:
            review = obj.review
            return {
                "id": review.id,
                "rating": review.rating,
                "feedback": review.feedback_text,
                "review_period_start": review.employment_record.start_date,
                "review_period_end": review.employment_record.end_date,
                "submitted_at": review.created_at,
                "is_visible": review.is_visible,
            }
        return None
    
    def get_employment_record_details(self, obj):
        """Get employment record details if dispute is about work history"""
        if obj.employment_record:
            record = obj.employment_record
            return {
                "id": record.id,
                "department": record.department,
                "designation": record.designation,
                "employment_type": record.get_employment_type_display(),
                "start_date": record.start_date,
                "end_date": record.end_date,
                "status": record.get_status_display(),
            }
        return None
    
    def get_resolved_by_details(self, obj):
        """Get details of admin who resolved the dispute"""
        if obj.resolved_by:
            if hasattr(obj.resolved_by, 'admin_profile'):
                admin_profile = obj.resolved_by.admin_profile
                return {
                    "id": admin_profile.id,
                    "user_id": obj.resolved_by.id,
                    "first_name": admin_profile.first_name,
                    "last_name": admin_profile.last_name,
                    "admin_role": admin_profile.admin_role,
                }
            return {
                "id": None,
                "user_id": obj.resolved_by.id,
                "first_name": obj.resolved_by.username,
                "last_name": "",
                "admin_role": "system",
            }
        return None
    
    def get_messages_count(self, obj):
        return obj.messages.count()
    
    def get_is_urgent(self, obj):
        return obj.priority == Dispute.Priority.HIGH


class AdminDisputeUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating dispute status and priority"""
    
    class Meta:
        model = Dispute
        fields = ["status", "priority", "final_decision"]
    
    def validate_status(self, value):
        """Validate status transitions"""
        instance = getattr(self, 'instance', None)
        if instance and instance.status == Dispute.Status.RESOLVED:
            raise serializers.ValidationError("Cannot modify a resolved dispute.")
        return value


class AdminDisputeResolveSerializer(serializers.Serializer):
    """Serializer for resolving disputes"""
    final_decision = serializers.CharField(
        required=True,
        error_messages={
            "required": "Final decision is required to resolve the dispute.",
            "blank": "Final decision cannot be blank."
        }
    )
    
    def validate_final_decision(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Final decision cannot be empty.")
        return value.strip()
    
    def save(self, dispute, resolved_by):
        """Resolve the dispute with final decision"""
        dispute.status = Dispute.Status.RESOLVED
        dispute.final_decision = self.validated_data['final_decision']
        dispute.resolved_by = resolved_by
        dispute.resolved_at = timezone.now()
        dispute.save(update_fields=['status', 'final_decision', 'resolved_by', 'resolved_at', 'updated_at'])
        return dispute


class AdminDisputeMessageSerializer(serializers.ModelSerializer):
    """Serializer for dispute messages"""
    sender_details = serializers.SerializerMethodField()
    sender_role = serializers.SerializerMethodField()
    receiver_details = serializers.SerializerMethodField()
    recipient_type_display = serializers.CharField(source="get_recipient_type_display", read_only=True)
    attachment_url = serializers.SerializerMethodField()

    class Meta:
        model = DisputeMessage
        fields = [
            "id",
            "message",
            "attachment",
            "attachment_url",
            "sender_details",
            "sender_role",
            "receiver_details",
            "recipient_type",
            "recipient_type_display",
            "created_at",
            "updated_at",
        ]

    def get_sender_details(self, obj):
        """Get sender details based on their role"""
        user = obj.sender
        
        # Admin user
        if hasattr(user, 'admin_profile'):
            admin_profile = user.admin_profile
            return {
                "id": admin_profile.id,
                "user_id": user.id,
                "name": f"{admin_profile.first_name} {admin_profile.last_name}",
                "admin_role": admin_profile.admin_role,
            }
        
        # Employee user
        if hasattr(user, 'employee_profile'):
            employee_profile = user.employee_profile
            return {
                "id": employee_profile.id,
                "user_id": user.id,
                "name": employee_profile.full_name,
                "email": user.email,
            }
        
        # Employer user
        return {
            "id": None,
            "user_id": user.id,
            "name": user.username,
            "email": user.email,
        }
    
    def get_sender_role(self, obj):
        """Get sender's role"""
        user = obj.sender
        return user.role

    def get_receiver_details(self, obj):
        """Get receiver details for this message's conversation thread (employee or employer side)"""
        dispute = obj.dispute

        if obj.recipient_type == DisputeMessage.RecipientType.EMPLOYER:
            company = dispute.company
            if obj.sender_id == company.owner_user_id:
                return {
                    "id": None,
                    "user_id": None,
                    "name": "Admin",
                    "role": "admin",
                }
            return {
                "id": company.id,
                "user_id": company.owner_user_id,
                "name": company.company_name,
                "email": company.owner_user.email,
                "role": "employer",
            }

        # EMPLOYEE thread
        employee = dispute.employee
        if obj.sender_id == employee.user_id:
            return {
                "id": None,
                "user_id": None,
                "name": "Admin",
                "role": "admin",
            }
        return {
            "id": employee.id,
            "user_id": employee.user_id,
            "name": employee.full_name,
            "email": employee.user.email,
            "role": "employee",
        }

    def get_attachment_url(self, obj):
        """Get attachment URL if available"""
        if obj.attachment:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.attachment.url)
            return obj.attachment.url
        return None


class AdminCreateDisputeMessageSerializer(serializers.ModelSerializer):
    """Serializer for creating dispute messages by admin"""

    recipient_type = serializers.ChoiceField(choices=DisputeMessage.RecipientType.choices, required=True)

    class Meta:
        model = DisputeMessage
        fields = ["message", "attachment", "recipient_type"]

    def validate_message(self, value):
        """Validate message content"""
        if not value or not value.strip():
            raise serializers.ValidationError("Message cannot be empty.")
        return value.strip()
    
    def create(self, validated_data):
        """Create message with dispute and sender from context"""
        validated_data['dispute'] = self.context['dispute']
        validated_data['sender'] = self.context['sender']
        return super().create(validated_data)


class AdminDisputeStatsSerializer(serializers.Serializer):
    """Serializer for dispute management statistics"""
    total_disputes = serializers.IntegerField()
    total_open_disputes = serializers.IntegerField()
    total_urgent_disputes = serializers.IntegerField()
    total_investigating_disputes = serializers.IntegerField()
    total_resolved_disputes = serializers.IntegerField()
    total_rejected_disputes = serializers.IntegerField()
    disputes_this_month = serializers.IntegerField()
    resolution_rate = serializers.FloatField()