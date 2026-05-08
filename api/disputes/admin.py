from django.contrib import admin

from api.disputes.models import Dispute, DisputeMessage

admin.site.register(Dispute)
admin.site.register(DisputeMessage)
