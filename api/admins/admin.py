from django.contrib import admin

from api.admins.models import AdminProfile, AdminInvitation


@admin.register(AdminProfile)
class AdminProfileAdmin(admin.ModelAdmin):
    list_display = ["id", "full_name", "admin_role", "is_active", "created_at"]
    list_filter = ["admin_role", "is_active", "created_at"]
    search_fields = ["first_name", "last_name", "user__email"]
    readonly_fields = ["created_at", "updated_at", "last_login_at"]


@admin.register(AdminInvitation)
class AdminInvitationAdmin(admin.ModelAdmin):
    list_display = ["id", "email", "admin_role", "status", "invited_by", "created_at"]
    list_filter = ["admin_role", "status", "created_at"]
    search_fields = ["email", "invited_admin_name"]
    readonly_fields = ["token", "created_at", "updated_at", "accepted_at"]