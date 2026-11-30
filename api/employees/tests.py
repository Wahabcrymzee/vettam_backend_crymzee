import io
import shutil
import tempfile
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from api.admins.models import AdminActivityLog, AdminProfile
from api.companies.models import Company
from api.disputes.models import Dispute
from api.employees.models import (
    EmployeeAccountEvent,
    EmployeeBankDetail,
    EmployeeProfile,
    EmployeeRejoinRequest,
)
from api.employees.services import account_lifecycle, emails
from api.employment.models import EmploymentRecord
from api.jwtauth.models import OTP
from api.notifications.models import Notification
from api.reviews.models import PerformanceReview

User = get_user_model()

PASSWORD = "OldPass@123"
NEW_PASSWORD = "NewPass@456"
SEND_EMAIL = "api.core.sendmail.send_templated_email"

TEST_SETTINGS = dict(
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
    REJOIN_REJECTION_COOLDOWN_DAYS=7,
    REJOIN_REQUEST_EXPIRY_DAYS=30,
)


def png_upload(name="pic.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def make_employee(*, email="emp@example.com", nin="12345678901", phone="+2348011111111", password=PASSWORD):
    user = User.objects.create_user(
        username=User.generate_username(email, User.Role.EMPLOYEE),
        password=password,
        email=email,
        phone_number=phone,
        role=User.Role.EMPLOYEE,
        is_verified=True,
    )
    profile = EmployeeProfile.objects.create(
        user=user,
        first_name="Ada",
        last_name="Obi",
        nin_number=nin,
        date_of_birth=date(1990, 1, 15),
        gender=EmployeeProfile.Gender.FEMALE,
        designation="Engineer",
        industry="Tech",
        address="1 Street",
        city="Lagos",
        state="Lagos",
        country="Nigeria",
    )
    return profile


def make_employer(*, email="owner@acme.example.com", reg="1001", name="Acme Ltd"):
    owner = User.objects.create_user(
        username=User.generate_username(email, User.Role.EMPLOYER),
        password=PASSWORD,
        email=email,
        role=User.Role.EMPLOYER,
    )
    company = Company.objects.create(
        owner_user=owner,
        company_name=name,
        registration_number=reg,
        business_email=email,
    )
    return owner, company


def make_admin(*, email="admin@vettamhr.example.com", role=AdminProfile.AdminRole.SUPER_ADMIN):
    user = User.objects.create_user(
        username=User.generate_username(email, User.Role.ADMIN),
        password=PASSWORD,
        email=email,
        role=User.Role.ADMIN,
    )
    AdminProfile.objects.create(user=user, admin_role=role, first_name="Ad", last_name="Min")
    return user


def make_create_otp(email):
    return OTP.objects.create(
        code="1234",
        identifier=email,
        type="create",
        timeout=timezone.now() + timedelta(minutes=5),
        role=User.Role.EMPLOYEE,
        used=True,
    )


@override_settings(**TEST_SETTINGS)
class AccountLifecycleTestBase(APITestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_root = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_root)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        shutil.rmtree(cls._media_root, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.client = APIClient()
        self.profile = make_employee()
        self.owner, self.company = make_employer()
        self.record = EmploymentRecord.objects.create(
            employee=self.profile,
            company=self.company,
            start_date=date(2024, 1, 1),
            designation="Engineer",
            onboarded_by=self.owner,
        )
        self.review = PerformanceReview.objects.create(
            employment_record=self.record,
            employee=self.profile,
            company=self.company,
            reviewer=self.owner,
            rating=4,
            feedback_text="Good",
        )

    def login_employee(self, email="emp@example.com", password=PASSWORD):
        return self.client.post(
            "/api/auth/login/employee/",
            {"email": email, "password": password, "role": "employee"},
            format="json",
        )

    def close_account(self, profile=None):
        profile = profile or self.profile
        with mock.patch(SEND_EMAIL), self.captureOnCommitCallbacks(execute=True):
            account_lifecycle.delete_employee_account(user=profile.user, password=PASSWORD)
        profile.refresh_from_db()
        profile.user.refresh_from_db()
        return profile

    def register_payload(self, *, email, nin, phone="+2348022222222", first_name="Adaeze"):
        otp = make_create_otp(email)
        return {
            "first_name": first_name,
            "last_name": "Obi",
            "profile_picture": png_upload(),
            "email": email,
            "phone_number": phone,
            "nin_number": nin,
            "date_of_birth": "01/15/1990",
            "designation": "Senior Engineer",
            "industry": "Fintech",
            "verification_token": otp.verification_token,
            "password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        }

    def register(self, **kwargs):
        with mock.patch(SEND_EMAIL) as send, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/auth/register/employee/", self.register_payload(**kwargs), format="multipart"
            )
        return response, send


class EmployeeAccountDeletionTests(AccountLifecycleTestBase):
    def test_preview_lists_active_employment_and_disputes(self):
        Dispute.objects.create(
            employee=self.profile, company=self.company, review=self.review,
            dispute_type=Dispute.DisputeType.REVIEW, title="t", reason="r",
        )
        self.client.force_authenticate(self.profile.user)
        response = self.client.get("/api/employee/account/delete/preview/")
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(len(data["active_employments"]), 1)
        self.assertEqual(data["active_employments"][0]["company_name"], "Acme Ltd")
        self.assertEqual(data["open_disputes_count"], 1)
        self.assertIn("removed", data["retention"])

    def test_wrong_password_changes_nothing(self):
        self.client.force_authenticate(self.profile.user)
        response = self.client.post("/api/employee/account/delete/", {"password": "nope"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["messages"]["code"], "invalid_password")
        self.profile.user.refresh_from_db()
        self.assertFalse(self.profile.user.is_deleted)
        self.assertTrue(self.profile.user.is_active)

    def test_delete_applies_retention_rules(self):
        EmployeeBankDetail.objects.create(
            employee=self.profile, bank_name="B", account_name="A", account_number="1",
            account_type=EmployeeBankDetail.AccountType.SAVINGS,
        )
        open_dispute = Dispute.objects.create(
            employee=self.profile, company=self.company, review=self.review,
            dispute_type=Dispute.DisputeType.REVIEW, title="t", reason="r",
        )
        resolved_dispute = Dispute.objects.create(
            employee=self.profile, company=self.company, review=self.review,
            dispute_type=Dispute.DisputeType.REVIEW, title="t2", reason="r",
            status=Dispute.Status.RESOLVED,
        )
        Notification.objects.create(user=self.profile.user, title="x", body="y")
        login = self.login_employee()
        self.assertEqual(login.status_code, 200)
        refresh = login.json()["refresh"]

        self.client.force_authenticate(self.profile.user)
        with mock.patch(SEND_EMAIL) as send, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/employee/account/delete/", {"password": PASSWORD, "reason": "Leaving"}, format="json"
            )
        self.assertEqual(response.status_code, 200)

        user = User.objects.get(pk=self.profile.user_id)
        profile = EmployeeProfile.objects.get(pk=self.profile.pk)
        self.record.refresh_from_db()
        open_dispute.refresh_from_db()
        resolved_dispute.refresh_from_db()

        # Account closed, identity data kept, credentials removed.
        self.assertEqual(user.account_status, User.AccountStatus.DELETED)
        self.assertFalse(user.is_active)
        self.assertIsNotNone(user.deleted_at)
        self.assertTrue(user.username.startswith(f"deleted:{user.pk}:"))
        self.assertEqual(user.email, "emp@example.com")
        self.assertEqual(user.phone_number, "+2348011111111")
        self.assertFalse(user.has_usable_password())
        self.assertEqual(profile.nin_number, "12345678901")
        self.assertEqual(profile.first_name, "Ada")
        self.assertEqual(profile.date_of_birth, date(1990, 1, 15))
        for field in ("gender", "designation", "industry", "address", "city", "state", "country"):
            self.assertIsNone(getattr(profile, field), field)
        self.assertFalse(EmployeeBankDetail.objects.filter(employee=profile).exists())
        self.assertFalse(Notification.objects.filter(user=user).exists())

        # History kept, active employment closed, open disputes withdrawn.
        self.assertEqual(self.record.status, EmploymentRecord.Status.ACCOUNT_CLOSED)
        self.assertEqual(self.record.end_date, timezone.localdate())
        self.assertTrue(PerformanceReview.objects.filter(pk=self.review.pk).exists())
        self.assertEqual(open_dispute.status, Dispute.Status.WITHDRAWN)
        self.assertEqual(resolved_dispute.status, Dispute.Status.RESOLVED)

        # Sessions revoked.
        self.assertTrue(
            BlacklistedToken.objects.filter(token__in=OutstandingToken.objects.filter(user=user)).exists()
        )
        self.client.force_authenticate(None)
        refresh_response = self.client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(refresh_response.status_code, 401)

        # Audit + employer notified (in-app and email) + confirmation email to the employee.
        event = EmployeeAccountEvent.objects.get(employee=profile, event=EmployeeAccountEvent.Event.DELETED)
        self.assertEqual(event.reason, "Leaving")
        self.assertEqual(event.metadata["closed_employment_record_ids"], [self.record.id])
        self.assertTrue(
            Notification.objects.filter(
                user=self.owner, notification_type=Notification.NotificationType.EMPLOYEE_ACCOUNT_CLOSED
            ).exists()
        )
        recipients = [call.kwargs["to"] for call in send.call_args_list]
        self.assertIn("owner@acme.example.com", recipients)
        self.assertIn("emp@example.com", recipients)
        for call in send.call_args_list:
            self.assertEqual(call.kwargs["template"], "account_lifecycle_email.html")

    def test_closed_account_cannot_log_in(self):
        self.close_account()
        response = self.login_employee()
        self.assertEqual(response.status_code, 400)

    def test_deleting_twice_is_rejected(self):
        self.close_account()
        with self.assertRaises(account_lifecycle.AccountLifecycleError) as ctx:
            account_lifecycle.delete_employee_account(user=self.profile.user, password=PASSWORD)
        self.assertEqual(ctx.exception.code, "account_already_closed")


class ClosedAccountWriteGuardTests(AccountLifecycleTestBase):
    def setUp(self):
        super().setUp()
        self.close_account()
        self.client.force_authenticate(self.owner)

    def assert_closed_nin(self, response):
        self.assertEqual(response.status_code, 409, response.content)
        messages = response.json()["messages"]
        self.assertEqual(messages["code"], "nin_belongs_to_closed_account")
        self.assertIn("must rejoin", messages["nin_number"][0])

    def test_employer_cannot_add_new_employee_with_closed_nin(self):
        with mock.patch("api.core.sendmail.send_employee_welcome_email"):
            response = self.client.post(
                "/api/employer/employees/add/",
                {
                    "first_name": "New", "last_name": "Person",
                    "profile_picture": png_upload(),
                    "email": "new@example.com", "phone_number": "+2348033333333",
                    "nin_number": "12345678901", "date_of_birth": "01/15/1990",
                    "designation": "Dev", "industry": "Tech", "confirm_accuracy": True,
                },
                format="multipart",
            )
        self.assert_closed_nin(response)

    def test_employer_cannot_look_up_or_onboard_closed_nin(self):
        payload = {"nin_number": "12345678901", "phone_number": "+2348011111111"}
        self.assert_closed_nin(self.client.post("/api/employer/employees/lookup/", payload, format="json"))
        self.assert_closed_nin(self.client.post("/api/employer/employees/onboard/", payload, format="json"))
        self.assertFalse(
            EmploymentRecord.objects.filter(employee=self.profile, status=EmploymentRecord.Status.ACTIVE).exists()
        )

    def test_employer_cannot_review_closed_employee(self):
        response = self.client.post(
            "/api/employer/employees/review/",
            {"employment_record_id": self.record.id, "rating": 5, "feedback_text": "x"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PerformanceReview.objects.filter(employee=self.profile).count(), 1)

    def test_employer_detail_hides_contact_details(self):
        response = self.client.get(f"/api/employer/employees/{self.record.id}/detail/")
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertTrue(data["account_closed"])
        self.assertIsNone(data["email"])
        self.assertIsNone(data["nin_number"])
        self.assertIsNone(data["phone_number"])

    def test_admin_cannot_activate_edit_or_deactivate_closed_account(self):
        admin = make_admin()
        self.client.force_authenticate(admin)
        base = f"/api/admin/employees/{self.profile.id}/"
        for response in (
            self.client.patch(base + "activate/"),
            self.client.patch(base + "deactivate/"),
            self.client.patch(base, {"first_name": "X", "password": PASSWORD}, format="json"),
        ):
            self.assertEqual(response.status_code, 409, response.content)
        self.profile.user.refresh_from_db()
        self.assertTrue(self.profile.user.is_deleted)
        self.assertFalse(self.profile.user.is_active)

    def test_admin_cannot_act_on_withdrawn_dispute(self):
        dispute = Dispute.objects.create(
            employee=self.profile, company=self.company, review=self.review,
            dispute_type=Dispute.DisputeType.REVIEW, title="t", reason="r",
            status=Dispute.Status.WITHDRAWN,
        )
        self.client.force_authenticate(make_admin())
        response = self.client.post(
            f"/api/admin/disputes/{dispute.id}/resolve/", {"final_decision": "x"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        dispute.refresh_from_db()
        self.assertEqual(dispute.status, Dispute.Status.WITHDRAWN)

    def test_closed_employee_receives_no_notifications(self):
        from api.notifications.services import notify_user

        self.assertIsNone(notify_user(self.profile.user, title="t", body="b"))


class AdminDeactivationStatusTests(AccountLifecycleTestBase):
    def test_deactivate_and_activate_keep_account_status_in_sync(self):
        self.client.force_authenticate(make_admin())
        base = f"/api/admin/employees/{self.profile.id}/"
        self.assertEqual(self.client.patch(base + "deactivate/").status_code, 200)
        self.profile.user.refresh_from_db()
        self.assertEqual(self.profile.user.account_status, User.AccountStatus.DEACTIVATED)
        self.assertEqual(self.client.patch(base + "activate/").status_code, 200)
        self.profile.user.refresh_from_db()
        self.assertEqual(self.profile.user.account_status, User.AccountStatus.ACTIVE)


class RejoinFlowTests(AccountLifecycleTestBase):
    def setUp(self):
        super().setUp()
        self.close_account()
        self.admin = make_admin()

    def submit(self, **overrides):
        kwargs = {"email": "ada.new@example.com", "nin": "12345678901"}
        kwargs.update(overrides)
        return self.register(**kwargs)

    def test_registration_with_closed_nin_creates_rejoin_request(self):
        users_before = User.objects.count()
        response, send = self.submit()
        self.assertEqual(response.status_code, 202, response.content)
        data = response.json()["data"]
        self.assertEqual(data["status"], "rejoin_pending")
        self.assertNotIn("access", response.json())
        self.assertIn("a***@example.com", data["message"])

        rejoin = EmployeeRejoinRequest.objects.get(pk=data["request_id"])
        self.assertEqual(rejoin.employee, self.profile)
        self.assertEqual(rejoin.status, EmployeeRejoinRequest.Status.PENDING)
        self.assertTrue(rejoin.password_hash.startswith("pbkdf2_"))
        self.assertEqual(User.objects.count(), users_before)
        self.assertTrue(OTP.objects.filter(identifier="ada.new@example.com", token_used=True).exists())
        self.assertTrue(
            Notification.objects.filter(
                user=self.admin, notification_type=Notification.NotificationType.REJOIN_REQUESTED
            ).exists()
        )
        self.assertEqual(send.call_args.kwargs["to"], "ada.new@example.com")

    def test_rejoin_with_the_same_email_as_before(self):
        response, _ = self.submit(email="emp@example.com")
        self.assertEqual(response.status_code, 202, response.content)

    def test_second_submission_while_pending_is_rejected_with_message(self):
        self.submit()
        response, _ = self.submit(email="other@example.com")
        self.assertEqual(response.status_code, 409)
        messages = response.json()["messages"]
        self.assertEqual(messages["code"], "rejoin_pending")
        self.assertIn("already under review", messages["nin_number"][0])

    def test_login_while_pending_shows_specific_message(self):
        self.submit()
        response = self.login_employee(email="ada.new@example.com", password=NEW_PASSWORD)
        self.assertEqual(response.status_code, 400)
        messages = response.json()["messages"]
        self.assertEqual(messages["code"], "rejoin_pending")
        # Wrong password gets the generic error.
        response = self.login_employee(email="ada.new@example.com", password="Wrong@1234")
        self.assertNotEqual(response.json()["messages"].get("code"), "rejoin_pending")

    def test_admin_approval_restores_account_with_request_details(self):
        response, _ = self.submit()
        request_id = response.json()["data"]["request_id"]
        self.client.force_authenticate(self.admin)

        detail = self.client.get(f"/api/admin/rejoin-requests/{request_id}/")
        self.assertEqual(detail.status_code, 200)
        comparison = {row["field"]: row for row in detail.json()["data"]["comparison"]}
        self.assertFalse(comparison["email"]["matches"])
        self.assertFalse(comparison["first_name"]["matches"])
        self.assertTrue(comparison["last_name"]["matches"])
        self.assertEqual(detail.json()["data"]["previous_closures"], 1)

        with mock.patch(SEND_EMAIL) as send, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/api/admin/rejoin-requests/{request_id}/approve/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(send.call_args.kwargs["to"], "ada.new@example.com")

        user = User.objects.get(pk=self.profile.user_id)
        profile = EmployeeProfile.objects.get(pk=self.profile.pk)
        rejoin = EmployeeRejoinRequest.objects.get(pk=request_id)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(user.is_active)
        self.assertIsNone(user.deleted_at)
        self.assertEqual(user.email, "ada.new@example.com")
        self.assertEqual(user.username, "ada.new@example.com_employee")
        self.assertEqual(user.phone_number, "+2348022222222")
        self.assertEqual(profile.first_name, "Adaeze")
        self.assertEqual(profile.designation, "Senior Engineer")
        self.assertTrue(profile.profile_picture)
        self.assertEqual(rejoin.status, EmployeeRejoinRequest.Status.APPROVED)
        self.assertEqual(rejoin.password_hash, "")
        self.assertEqual(rejoin.reviewed_by, self.admin)
        self.assertTrue(AdminActivityLog.objects.filter(action=AdminActivityLog.Action.REJOIN_APPROVED).exists())

        # Same profile, so history is intact.
        self.assertEqual(EmploymentRecord.objects.filter(employee=profile).count(), 1)
        self.assertEqual(PerformanceReview.objects.filter(employee=profile).count(), 1)

        # New credentials work, old ones don't.
        self.client.force_authenticate(None)
        self.assertEqual(self.login_employee(email="ada.new@example.com", password=NEW_PASSWORD).status_code, 200)
        self.assertEqual(self.login_employee(email="emp@example.com", password=PASSWORD).status_code, 400)

        # Employers can onboard the person again with the NIN + new phone.
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            "/api/employer/employees/onboard/",
            {"nin_number": "12345678901", "phone_number": "+2348022222222"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_approval_fails_when_email_taken_meanwhile(self):
        response, _ = self.submit()
        request_id = response.json()["data"]["request_id"]
        make_employee(email="ada.new@example.com", nin="99999999999", phone="+2348099999999")
        self.client.force_authenticate(self.admin)
        response = self.client.post(f"/api/admin/rejoin-requests/{request_id}/approve/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["messages"]["code"], "email_taken")
        self.profile.user.refresh_from_db()
        self.assertTrue(self.profile.user.is_deleted)

    def test_rejection_requires_reason_and_starts_cooldown(self):
        response, _ = self.submit()
        request_id = response.json()["data"]["request_id"]
        self.client.force_authenticate(self.admin)
        self.assertEqual(
            self.client.post(f"/api/admin/rejoin-requests/{request_id}/reject/", {}, format="json").status_code,
            400,
        )
        with mock.patch(SEND_EMAIL) as send, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                f"/api/admin/rejoin-requests/{request_id}/reject/",
                {"reason": "Details do not match our records."},
                format="json",
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(send.call_args.kwargs["context"]["details"]["rows"][1][1], "Details do not match our records.")
        rejoin = EmployeeRejoinRequest.objects.get(pk=request_id)
        self.assertEqual(rejoin.status, EmployeeRejoinRequest.Status.REJECTED)
        self.assertEqual(rejoin.password_hash, "")
        self.profile.user.refresh_from_db()
        self.assertTrue(self.profile.user.is_deleted)

        # Retry during the cooldown -> 429 with the retry date.
        self.client.force_authenticate(None)
        response, _ = self.submit(email="again@example.com")
        self.assertEqual(response.status_code, 429)
        messages = response.json()["messages"]
        self.assertEqual(messages["code"], "rejoin_cooldown")
        self.assertIn("You can submit a new request after", messages["nin_number"][0])
        self.assertIn("retry_after", messages)

        # After the cooldown -> a new request is accepted.
        EmployeeRejoinRequest.objects.filter(pk=request_id).update(
            reviewed_at=timezone.now() - timedelta(days=8)
        )
        response, _ = self.submit(email="again2@example.com")
        self.assertEqual(response.status_code, 202, response.content)

    def test_expired_request_allows_resubmission(self):
        response, _ = self.submit()
        request_id = response.json()["data"]["request_id"]
        EmployeeRejoinRequest.objects.filter(pk=request_id).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(account_lifecycle.expire_stale_rejoin_requests(), 1)
        rejoin = EmployeeRejoinRequest.objects.get(pk=request_id)
        self.assertEqual(rejoin.status, EmployeeRejoinRequest.Status.EXPIRED)
        self.assertEqual(rejoin.password_hash, "")
        response, _ = self.submit(email="later@example.com")
        self.assertEqual(response.status_code, 202, response.content)

    def test_dispute_manager_cannot_review_rejoin_requests(self):
        manager = make_admin(email="dm@vettamhr.example.com", role=AdminProfile.AdminRole.DISPUTE_MANAGER)
        self.client.force_authenticate(manager)
        self.assertEqual(self.client.get("/api/admin/rejoin-requests/").status_code, 403)

    def test_admin_lists_pending_requests(self):
        self.submit()
        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/admin/rejoin-requests/?status=pending")
        self.assertEqual(response.status_code, 200)
        rows = response.json()["data"]["data"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mismatch_count"], 3)  # first name, email, phone


class ClosedAccountIdentityReuseTests(AccountLifecycleTestBase):
    def test_closed_accounts_email_can_be_used_with_a_different_nin(self):
        self.close_account()
        response, _ = self.register(email="emp@example.com", nin="10987654321", phone="+2348011111111")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIn("access", response.json())
        new_user = User.objects.get(username="emp@example.com_employee")
        self.assertNotEqual(new_user.pk, self.profile.user_id)

    def test_active_nin_still_rejected(self):
        response, _ = self.register(email="x@example.com", nin="12345678901")
        self.assertEqual(response.status_code, 400)
        self.assertIn("NIN already exists", str(response.json()))


@override_settings(**TEST_SETTINGS)
class LifecycleEmailTemplateTests(APITestCase):
    def test_single_template_renders_every_email(self):
        sent = []
        rejoin = EmployeeRejoinRequest(
            pk=7, email="a@example.com", first_name="Ada", last_name="Obi",
            rejection_reason="Mismatch", created_at=timezone.now(),
        )
        record = EmploymentRecord(designation="Dev", start_date=date(2024, 1, 1), end_date=date(2026, 11, 9))
        with mock.patch("api.core.sendmail._send_async", side_effect=sent.append):
            emails.send_account_closed_confirmation(email="a@example.com", first_name="Ada", closed_at=timezone.now())
            emails.send_employee_account_closed_to_employer(
                email="o@example.com", company_name="Acme", employee_name="Ada Obi", record=record
            )
            emails.send_rejoin_request_received(rejoin_request=rejoin)
            emails.send_rejoin_request_approved(rejoin_request=rejoin)
            emails.send_rejoin_request_rejected(rejoin_request=rejoin, retry_after=timezone.now())
        self.assertEqual(len(sent), 5)
        html_bodies = [msg.alternatives[0][0] for msg in sent]
        for html in html_bodies:
            self.assertIn("Employee Reputation & Employment Network", html)
        self.assertIn("Mismatch", html_bodies[4])
        self.assertIn("Account closed", html_bodies[1])
