from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

# from api.core.sendmail import send_confirmation_code  # Not needed for this function


def send_admin_invitation_email(invitation):
    """
    Send admin invitation email to the invited user.
    """
    try:
        # Build invitation acceptance URL
        # FRONTEND_URL points to the admin accept-invite page; append the invitation token
        base_url = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
        acceptance_url = f"{base_url}/{invitation.token}"
        
        # Email context
        context = {
            "invitation": invitation,
            "invited_by": invitation.invited_by.admin_profile.full_name if hasattr(invitation.invited_by, "admin_profile") else invitation.invited_by.email,
            "admin_role_display": invitation.get_admin_role_display(),
            "acceptance_url": acceptance_url,
            "expiry_days": (invitation.expires_at - invitation.created_at).days,
        }
        
        # Email subject and body
        subject = f"VettamHR Admin Invitation - {invitation.get_admin_role_display()}"
        
        # HTML email body
        html_message = render_to_string("admins/invitation_email.html", context)
        
        # Plain text fallback
        plain_message = f"""
You have been invited to join VettamHR as a {invitation.get_admin_role_display()}.

Invited by: {context['invited_by']}
Role: {context['admin_role_display']}

To accept this invitation, please visit:
{acceptance_url}

This invitation will expire in {context['expiry_days']} days.

If you have any questions, please contact the administrator who sent this invitation.

Best regards,
VettamHR Team
        """.strip()
        
        # Send email
        send_mail(
            subject=subject,
            message=plain_message,
            html_message=html_message,
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@vettamhr.com"),
            recipient_list=[invitation.email],
            fail_silently=False,
        )
        
        return True
        
    except Exception as e:
        # Log error in production
        print(f"Failed to send admin invitation email: {str(e)}")
        return False


def mark_expired_invitations():
    """
    Mark expired invitations as expired.
    This can be run as a periodic task.
    """
    from django.utils import timezone
    from api.admins.models import AdminInvitation
    
    expired_count = AdminInvitation.objects.filter(
        status=AdminInvitation.Status.PENDING,
        expires_at__lt=timezone.now()
    ).update(status=AdminInvitation.Status.EXPIRED)
    
    return expired_count