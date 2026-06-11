from django.urls import re_path
from api.disputes.consumers import DisputeAdminEmployeeChat, DisputeAdminEmployerChat

websocket_urlpatterns = [
    # Employee chat room for dispute
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employee/$",
        DisputeAdminEmployeeChat.as_asgi()
    ),
    # Employer chat room for dispute
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employer/$",
        DisputeAdminEmployerChat.as_asgi()
    ),
]
