from django.contrib import admin

from api.employees.models import (
    EmployeeAccountEvent,
    EmployeeBankDetail,
    EmployeeProfile,
    EmployeeRejoinRequest,
)

admin.site.register(EmployeeProfile)
admin.site.register(EmployeeBankDetail)


@admin.register(EmployeeAccountEvent)
class EmployeeAccountEventAdmin(admin.ModelAdmin):
    list_display = ("employee", "event", "actor", "created_at")
    list_filter = ("event",)
    search_fields = ("employee__nin_number", "employee__first_name", "employee__last_name")
    readonly_fields = [f.name for f in EmployeeAccountEvent._meta.fields]


@admin.register(EmployeeRejoinRequest)
class EmployeeRejoinRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "email", "status", "created_at", "expires_at", "reviewed_by")
    list_filter = ("status",)
    search_fields = ("email", "phone_number", "employee__nin_number", "first_name", "last_name")
    exclude = ("password_hash",)
    readonly_fields = ("employee", "status", "reviewed_by", "reviewed_at")
