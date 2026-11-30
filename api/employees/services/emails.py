"""
Account-lifecycle emails (deletion / rejoin).

All of them render the single `account_lifecycle_email.html` template; each
function below only decides the wording.
"""
from api.core import sendmail

TEMPLATE = "account_lifecycle_email.html"


def _fmt_date(value):
    return value.strftime("%B %d, %Y") if value else "—"


def _send(*, to, subject, title, paragraphs, greeting=None, details=None, notice=None, closing=None):
    sendmail.send_templated_email(
        to=to,
        subject=subject,
        template=TEMPLATE,
        context={
            "title": title,
            "greeting": greeting,
            "paragraphs": paragraphs,
            "details": details,
            "notice": notice,
            "closing": closing,
        },
    )


def send_account_closed_confirmation(*, email, first_name, closed_at):
    _send(
        to=email,
        subject="Your VettamHR account has been closed",
        title="Your account has been closed",
        greeting=f"Hello {first_name},",
        paragraphs=[
            f"Your VettamHR account was closed on {_fmt_date(closed_at)}. You have been signed out of all devices.",
            "Your employment history, performance reviews and dispute records are kept as employment records "
            "and can no longer be changed. Your password, bank details, profile picture, address and other "
            "profile details have been removed.",
            "If you want to use VettamHR again, register with the same NIN. Your request will be reviewed by "
            "our team and, once approved, your previous history will be restored.",
        ],
        notice="If you did not close your account, please contact our support team immediately.",
    )


def send_employee_account_closed_to_employer(*, email, company_name, employee_name, record):
    _send(
        to=email,
        subject=f"{employee_name} has closed their VettamHR account",
        title="An employee closed their account",
        greeting=f"Hello {company_name} team,",
        paragraphs=[
            f"{employee_name} has closed their VettamHR account. Their active employment at "
            f"{company_name} has been ended with the status \"Account closed\".",
            "Past performance reviews stay in your records. To work with this person on VettamHR again, they "
            "must first rejoin the platform; you can then onboard them using their NIN.",
        ],
        details={
            "heading": "Employment Record",
            "rows": [
                ("Employee", employee_name),
                ("Designation", record.designation or "—"),
                ("Start date", _fmt_date(record.start_date)),
                ("End date", _fmt_date(record.end_date)),
                ("Status", "Account closed"),
            ],
        },
    )


def send_rejoin_request_received(*, rejoin_request):
    _send(
        to=rejoin_request.email,
        subject="We received your VettamHR rejoin request",
        title="Rejoin request received",
        greeting=f"Hello {rejoin_request.first_name},",
        paragraphs=[
            "The NIN you registered with belongs to a VettamHR account that was previously closed, so we have "
            "sent a rejoin request to our team for review.",
            "You will receive another email at this address once your request has been reviewed. You won't be "
            "able to log in until it is approved.",
        ],
        details={
            "heading": "Request Details",
            "rows": [
                ("Request ID", f"#{rejoin_request.pk}"),
                ("Submitted", _fmt_date(rejoin_request.created_at)),
                ("Email", rejoin_request.email),
            ],
        },
    )


def send_rejoin_request_approved(*, rejoin_request):
    _send(
        to=rejoin_request.email,
        subject="Welcome back to VettamHR",
        title="Your rejoin request was approved",
        greeting=f"Hello {rejoin_request.first_name},",
        paragraphs=[
            "Good news — your rejoin request has been approved and your VettamHR account is active again.",
            "Log in with the email address and password you registered with. Your previous employment history "
            "and reviews have been restored. Please add your bank details again from your profile.",
        ],
        details={
            "heading": "Your Login",
            "rows": [("Email", rejoin_request.email)],
        },
    )


def send_rejoin_request_rejected(*, rejoin_request, retry_after):
    _send(
        to=rejoin_request.email,
        subject="Update on your VettamHR rejoin request",
        title="Your rejoin request was declined",
        greeting=f"Hello {rejoin_request.first_name},",
        paragraphs=[
            "After reviewing your rejoin request, our team was unable to approve it.",
        ],
        details={
            "heading": "Review Outcome",
            "rows": [
                ("Request ID", f"#{rejoin_request.pk}"),
                ("Reason", rejoin_request.rejection_reason or "—"),
                ("You can apply again after", _fmt_date(retry_after)),
            ],
        },
        closing="If you believe this is a mistake, please contact our support team.",
    )
