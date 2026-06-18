from django.urls import re_path

from api.disputes.consumers import DisputeAdminEmployeeChat, DisputeAdminEmployerChat

websocket_urlpatterns = [
    # Admin ↔ Employee shared room (both connect here)
    re_path(r"^ws/disputes/(?P<dispute_id>\d+)/employee/$", DisputeAdminEmployeeChat.as_asgi()),
    # Admin ↔ Employer shared room (both connect here)
    re_path(r"^ws/disputes/(?P<dispute_id>\d+)/employer/$", DisputeAdminEmployerChat.as_asgi()),
]
