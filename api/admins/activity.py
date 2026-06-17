from api.admins.models import AdminActivityLog


def get_client_ip(request):
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_activity(admin_user, action, description, request=None, metadata=None):
    AdminActivityLog.objects.create(
        admin=admin_user,
        action=action,
        description=description,
        ip_address=get_client_ip(request) if request else None,
        metadata=metadata or {},
    )
