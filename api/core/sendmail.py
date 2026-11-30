import threading

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail, EmailMultiAlternatives
from django.utils.html import strip_tags
from django.template.loader import render_to_string

User = get_user_model()


def _send_async(msg):
    """Send an EmailMultiAlternatives message in a background thread."""
    thread = threading.Thread(target=msg.send, daemon=True)
    thread.start()


def send_confirmation_code(new_otp):
    subject = "The ShowRoom - OTP"
    from_email = settings.EMAIL_HOST_USER
    recipient_list = [new_otp.identifier]
    context = {"new_otp": new_otp.code}

    html_content = render_to_string("otp_code.html", context)
    text_content = strip_tags(html_content)

    msg = EmailMultiAlternatives(subject, text_content, from_email, recipient_list)
    msg.attach_alternative(html_content, "text/html")
    _send_async(msg)


def send_admin_error(subject, message, err_from):
    superusers = User.objects.filter(is_superuser=True)
    send_mail(f"{subject}", f"Error: {message} From:{err_from}", settings.EMAIL_HOST_USER, [user.email for user in superusers])


def send_employee_welcome_email(employee_profile, email: str, raw_password: str):
    """Send login credentials to a newly registered employee added by an employer."""
    subject = "Welcome to VettamHR – Your Account Details"
    from_email = settings.EMAIL_HOST_USER
    recipient_list = [email]

    context = {
        "first_name": employee_profile.first_name,
        "last_name": employee_profile.last_name,
        "email": email,
        "password": raw_password,
    }

    html_content = render_to_string("employee_welcome.html", context)
    text_content = strip_tags(html_content)

    msg = EmailMultiAlternatives(subject, text_content, from_email, recipient_list)
    msg.attach_alternative(html_content, "text/html")
    _send_async(msg)


def send_templated_email(*, to, subject: str, template: str, context: dict):
    """Render an HTML template and send it (plain-text fallback derived from the HTML)."""
    recipients = [to] if isinstance(to, str) else list(to)
    recipients = [r for r in recipients if r]
    if not recipients:
        return

    html_content = render_to_string(template, context)
    text_content = strip_tags(html_content)

    msg = EmailMultiAlternatives(subject, text_content, settings.EMAIL_HOST_USER, recipients)
    msg.attach_alternative(html_content, "text/html")
    _send_async(msg)
