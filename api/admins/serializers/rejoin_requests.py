from rest_framework import serializers

from api.employees.models import EmployeeAccountEvent, EmployeeRejoinRequest
from api.employment.models import EmploymentRecord

# (field label, attribute on the rejoin request, getter on the retained profile)
COMPARED_FIELDS = (
    ("first_name", lambda p: p.first_name),
    ("last_name", lambda p: p.last_name),
    ("date_of_birth", lambda p: p.date_of_birth),
    ("email", lambda p: p.user.email),
    ("phone_number", lambda p: p.user.phone_number),
)


def _image_url(field, request):
    if not field:
        return None
    url = field.url
    return request.build_absolute_uri(url) if request else url


class AdminRejoinRequestListSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    nin_number = serializers.CharField(source="employee.nin_number", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    full_name = serializers.SerializerMethodField()
    mismatch_count = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeRejoinRequest
        fields = (
            "id",
            "employee_id",
            "nin_number",
            "full_name",
            "email",
            "phone_number",
            "status",
            "status_display",
            "mismatch_count",
            "created_at",
            "expires_at",
            "reviewed_at",
        )

    def get_full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip()

    def get_mismatch_count(self, obj):
        return sum(1 for item in build_comparison(obj) if not item["matches"])


def build_comparison(rejoin_request):
    profile = rejoin_request.employee
    rows = []
    for field, getter in COMPARED_FIELDS:
        submitted = getattr(rejoin_request, field)
        on_record = getter(profile)
        if isinstance(submitted, str) and isinstance(on_record, str):
            matches = submitted.strip().lower() == on_record.strip().lower()
        else:
            matches = submitted == on_record
        rows.append({
            "field": field,
            "submitted": submitted,
            "on_record": on_record,
            "matches": matches,
        })
    return rows


class AdminRejoinRequestDetailSerializer(AdminRejoinRequestListSerializer):
    comparison = serializers.SerializerMethodField()
    submitted_profile_picture = serializers.SerializerMethodField()
    reviewed_by_email = serializers.CharField(source="reviewed_by.email", read_only=True, default=None)
    employment_history = serializers.SerializerMethodField()
    account_events = serializers.SerializerMethodField()
    previous_closures = serializers.SerializerMethodField()

    class Meta(AdminRejoinRequestListSerializer.Meta):
        fields = AdminRejoinRequestListSerializer.Meta.fields + (
            "first_name",
            "last_name",
            "date_of_birth",
            "designation",
            "industry",
            "submitted_profile_picture",
            "comparison",
            "rejection_reason",
            "reviewed_by_email",
            "employment_history",
            "account_events",
            "previous_closures",
        )

    def get_comparison(self, obj):
        return build_comparison(obj)

    def get_submitted_profile_picture(self, obj):
        return _image_url(obj.profile_picture, self.context.get("request"))

    def get_employment_history(self, obj):
        records = (
            EmploymentRecord.objects.filter(employee=obj.employee)
            .select_related("company")
            .order_by("-start_date", "-id")
        )
        return [
            {
                "id": record.id,
                "company_name": record.company.company_name,
                "designation": record.designation,
                "status": record.status,
                "start_date": record.start_date,
                "end_date": record.end_date,
            }
            for record in records
        ]

    def get_account_events(self, obj):
        events = EmployeeAccountEvent.objects.filter(employee=obj.employee).order_by("-created_at", "-id")
        return [
            {
                "event": event.event,
                "event_display": event.get_event_display(),
                "reason": event.reason,
                "created_at": event.created_at,
            }
            for event in events
        ]

    def get_previous_closures(self, obj):
        return EmployeeAccountEvent.objects.filter(
            employee=obj.employee, event=EmployeeAccountEvent.Event.DELETED
        ).count()


class AdminRejectRejoinRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(required=True, allow_blank=False, max_length=2000)
