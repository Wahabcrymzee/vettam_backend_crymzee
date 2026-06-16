from django.urls import re_path
from api.disputes.consumers import (
    DisputeAdminEmployeeChat,
    DisputeAdminEmployerChat,
    DisputeEmployeeAdminChat,
    DisputeEmployerAdminChat,
)

websocket_urlpatterns = [
    # ==================== ADMIN ↔ EMPLOYEE/EMPLOYER ====================
    # Admin and employees/employers connect to these rooms to communicate
    
    # Employee chat room - Admin and employees communicate here
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employee/$",
        DisputeAdminEmployeeChat.as_asgi()
    ),
    # Employer chat room - Admin and employers communicate here
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employer/$",
        DisputeAdminEmployerChat.as_asgi()
    ),
    
    # ==================== EMPLOYEE/EMPLOYER → ADMIN ====================
    # Separate rooms for employees and employers to initiate communication with admin
    
    # Employee to admin chat - Only the employee of the dispute can connect
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employee-admin/$",
        DisputeEmployeeAdminChat.as_asgi()
    ),
    # Employer to admin chat - Only the employer of the dispute can connect
    re_path(
        r"^ws/disputes/(?P<dispute_id>\d+)/employer-admin/$",
        DisputeEmployerAdminChat.as_asgi()
    ),
]
