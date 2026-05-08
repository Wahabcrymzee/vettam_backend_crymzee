from django.contrib import admin

from api.common.models import AuditLog

admin.site.register(AuditLog)
