from django.contrib import admin

from api.employment.models import EmploymentRecord


@admin.register(EmploymentRecord)
class EmploymentRecordAdmin(admin.ModelAdmin):
    list_display = [
        "id", "employee", "company", "status", "start_date", "review_due_date",
    ]
    list_filter = ["status", "company", "employment_type"]
    search_fields = [
        "employee__first_name", "employee__last_name",
        "company__company_name", "employee__nin_number",
    ]
    readonly_fields = ["onboarded_by", "offboarded_by", "start_date"]
    fieldsets = (
        ("Employment", {
            "fields": (
                "employee", "company", "department", "designation",
                "employment_type", "salary", "start_date", "end_date", "status",
                "notes", "offboard_review",
            ),
        }),
        ("Review Schedule", {
            "fields": ("review_due_date",),
            "description": (
                "Override the review due date here. "
                "By default it is set to start_date + REVIEW_DUE_MONTHS when the employee is onboarded."
            ),
        }),
        ("Audit", {
            "fields": ("onboarded_by", "offboarded_by"),
        }),
    )
