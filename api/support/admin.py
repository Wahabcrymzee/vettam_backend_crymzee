from django.contrib import admin

from api.support.models import Feedback, SupportTicket

admin.site.register(SupportTicket)
admin.site.register(Feedback)
