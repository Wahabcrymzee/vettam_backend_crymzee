from dataclasses import dataclass
from typing import Optional

from api.disputes.models import Dispute
from api.employees.models import EmployeeProfile
from api.employment.models import EmploymentRecord
from api.notifications.models import Notification

EMPLOYEE_REF_NOTIFICATION_TYPES = {
    Notification.NotificationType.EMPLOYEE_ADDED,
    Notification.NotificationType.EMPLOYEE_REMOVED,
    Notification.NotificationType.EMPLOYEE_HISTORY_UPDATED,
}

REVIEW_NOTIFICATION_TYPES = {
    Notification.NotificationType.REVIEW_DUE,
    Notification.NotificationType.REVIEW_PENDING,
    Notification.NotificationType.REVIEW_COMPLETED,
    Notification.NotificationType.REVIEW_OVERDUE,
}

DISPUTE_NOTIFICATION_TYPES = {
    Notification.NotificationType.DISPUTE_RAISED,
    Notification.NotificationType.DISPUTE_RESPONDED,
    Notification.NotificationType.DISPUTE_RESOLVED,
}


@dataclass(frozen=True)
class NotificationEmployeeContext:
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    industry: Optional[str] = None
    designation: Optional[str] = None
    employee_id: Optional[int] = None

    @property
    def has_values(self) -> bool:
        return any((self.first_name, self.last_name, self.industry, self.designation))

    @classmethod
    def from_profile(cls, employee, employment_record=None):
        if employee is None:
            return cls()

        designation = None
        if employment_record and employment_record.designation:
            designation = employment_record.designation
        else:
            designation = employee.designation

        return cls(
            first_name=employee.first_name,
            last_name=employee.last_name,
            industry=employee.industry,
            designation=designation,
            employee_id=employee.id,
        )

    @classmethod
    def from_data(cls, data):
        if not data:
            return cls()

        employee_id = data.get("employee_id")
        if employee_id is not None:
            employee_id = int(employee_id)

        return cls(
            first_name=data.get("first_name"),
            last_name=data.get("last_name"),
            industry=data.get("industry"),
            designation=data.get("designation"),
            employee_id=employee_id,
        )

    def merge(self, other: "NotificationEmployeeContext"):
        return NotificationEmployeeContext(
            first_name=self.first_name or other.first_name,
            last_name=self.last_name or other.last_name,
            industry=self.industry or other.industry,
            designation=self.designation or other.designation,
            employee_id=self.employee_id or other.employee_id,
        )

    def as_data(self) -> dict:
        payload = {}
        if self.employee_id is not None:
            payload["employee_id"] = self.employee_id
        if self.first_name is not None:
            payload["first_name"] = self.first_name
        if self.last_name is not None:
            payload["last_name"] = self.last_name
        if self.industry is not None:
            payload["industry"] = self.industry
        if self.designation is not None:
            payload["designation"] = self.designation
        return payload


def _safe_int(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _collect_resolution_ids_from_values(notification_type, ref_id, data):
    data = data or {}
    employee_id = _safe_int(data.get("employee_id"))
    record_id = _safe_int(data.get("record_id"))
    dispute_id = _safe_int(data.get("dispute_id"))

    if notification_type in EMPLOYEE_REF_NOTIFICATION_TYPES and ref_id:
        employee_id = employee_id or ref_id

    if notification_type in REVIEW_NOTIFICATION_TYPES:
        record_id = record_id or ref_id

    if notification_type in DISPUTE_NOTIFICATION_TYPES:
        dispute_id = dispute_id or ref_id

    return employee_id, record_id, dispute_id


def _collect_resolution_ids(notification):
    return _collect_resolution_ids_from_values(
        notification.notification_type,
        notification.ref_id,
        notification.data,
    )


def _get_employment_record(employee, record=None):
    if record is not None:
        return record
    if employee is None:
        return None
    return (
        EmploymentRecord.objects.filter(
            employee=employee,
            status=EmploymentRecord.Status.ACTIVE,
        )
        .order_by("-start_date", "-id")
        .first()
    )


def _resolve_context_from_maps(employee_id, record_id, dispute_id, data, employees_by_id, records_by_id, disputes_by_id):
    employee = employees_by_id.get(employee_id) if employee_id is not None else None
    record = records_by_id.get(record_id) if record_id is not None else None

    if employee is None and record is not None:
        employee = record.employee

    if employee is None and dispute_id is not None:
        dispute = disputes_by_id.get(dispute_id)
        employee = dispute.employee if dispute else None
        if record is None and dispute is not None and dispute.employment_record_id:
            record = records_by_id.get(dispute.employment_record_id)
            if record is None:
                record = EmploymentRecord.objects.select_related("employee").filter(
                    pk=dispute.employment_record_id
                ).first()

    record = _get_employment_record(employee, record)

    live_context = NotificationEmployeeContext.from_profile(employee, record)
    stored_context = NotificationEmployeeContext.from_data(data)
    return live_context.merge(stored_context)


def _resolve_context(employee_id, record_id, dispute_id, data=None):
    employees_by_id = {}
    records_by_id = {}
    disputes_by_id = {}

    if employee_id is not None:
        employee = EmployeeProfile.objects.filter(pk=employee_id).first()
        if employee is not None:
            employees_by_id[employee_id] = employee

    if record_id is not None:
        record = EmploymentRecord.objects.select_related("employee").filter(pk=record_id).first()
        if record is not None:
            records_by_id[record_id] = record

    if dispute_id is not None:
        dispute = Dispute.objects.select_related("employee").filter(pk=dispute_id).first()
        if dispute is not None:
            disputes_by_id[dispute_id] = dispute

    return _resolve_context_from_maps(
        employee_id,
        record_id,
        dispute_id,
        data,
        employees_by_id,
        records_by_id,
        disputes_by_id,
    )


def build_employee_lookup(notifications):
    employee_ids = set()
    record_ids = set()
    dispute_ids = set()
    resolution_map = {}

    for notification in notifications:
        employee_id, record_id, dispute_id = _collect_resolution_ids(notification)
        resolution_map[notification.id] = (employee_id, record_id, dispute_id)
        if employee_id is not None:
            employee_ids.add(employee_id)
        if record_id is not None:
            record_ids.add(record_id)
        if dispute_id is not None:
            dispute_ids.add(dispute_id)

    employees_by_id = EmployeeProfile.objects.in_bulk(employee_ids) if employee_ids else {}

    records_by_id = {}
    if record_ids:
        records_by_id = EmploymentRecord.objects.filter(
            id__in=record_ids
        ).select_related("employee").in_bulk()

    disputes_by_id = {}
    if dispute_ids:
        disputes_by_id = Dispute.objects.filter(
            id__in=dispute_ids
        ).select_related("employee").in_bulk()

    lookup = {}
    for notification in notifications:
        employee_id, record_id, dispute_id = resolution_map[notification.id]
        lookup[notification.id] = _resolve_context_from_maps(
            employee_id,
            record_id,
            dispute_id,
            notification.data,
            employees_by_id,
            records_by_id,
            disputes_by_id,
        )

    return lookup


def enrich_notification_data(notification_type, ref_id=None, data=None):
    """Attach employee profile fields to notification data when resolvable."""
    payload = dict(data or {})
    employee_id, record_id, dispute_id = _collect_resolution_ids_from_values(
        notification_type,
        ref_id,
        payload,
    )
    context = _resolve_context(employee_id, record_id, dispute_id, data=payload)
    if context.has_values:
        payload.update(context.as_data())
    return payload
