#!/usr/bin/env python3
"""
Generate VettamHR Backend System Design Document (PDF).
Run: python scripts/generate_sdd_pdf.py
Output: docs/VettamHR_System_Design_Document.pdf
"""

from datetime import date
from pathlib import Path

from fpdf import FPDF

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "docs"
OUTPUT_FILE = OUTPUT_DIR / "VettamHR_System_Design_Document.pdf"


class SDD(FPDF):
    def header(self):
        if self.page_no() > 1:
            self.set_font("Helvetica", "I", 8)
            self.set_text_color(100, 100, 100)
            self.cell(0, 8, "VettamHR Backend - System Design Document", align="L")
            self.cell(0, 8, f"Page {self.page_no()}", align="R", new_x="LMARGIN", new_y="NEXT")
            self.ln(2)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 10, f"Confidential | Generated {date.today().isoformat()}", align="C")

    def cover_page(self):
        self.add_page()
        self.ln(40)
        self.set_font("Helvetica", "B", 28)
        self.set_text_color(30, 60, 120)
        self.multi_cell(0, 14, "VettamHR Backend\nSystem Design Document", align="C")
        self.ln(10)
        self.set_font("Helvetica", "", 14)
        self.set_text_color(60, 60, 60)
        self.multi_cell(
            0, 8,
            "Employee Reputation & Employment Management Platform\nAPI & Infrastructure Architecture",
            align="C",
        )
        self.ln(20)
        self.set_font("Helvetica", "", 11)
        self.multi_cell(
            0, 7,
            f"Version: 1.0\nDate: {date.today().strftime('%B %d, %Y')}\n"
            "Stack: Django 5.2 | DRF | Channels | Celery | PostgreSQL | Redis",
            align="C",
        )

    def toc(self, entries):
        self.add_page()
        self.section_title("Table of Contents")
        self.set_font("Helvetica", "", 11)
        for num, title in entries:
            self.cell(15, 7, str(num) + ".")
            self.cell(0, 7, title, new_x="LMARGIN", new_y="NEXT")

    def section_title(self, title, level=1):
        self.ln(4 if level == 1 else 2)
        size = 16 if level == 1 else 13
        self.set_font("Helvetica", "B", size)
        if level == 1:
            self.set_text_color(30, 60, 120)
        else:
            self.set_text_color(50, 50, 50)
        self.multi_cell(0, 8, title)
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def subsection(self, title):
        self.section_title(title, level=2)

    def body(self, text):
        self.set_font("Helvetica", "", 10)
        self.multi_cell(0, 5.5, text)
        self.ln(2)

    def bullet(self, text, indent=10):
        x = self.get_x()
        self.set_font("Helvetica", "", 10)
        self.cell(indent)
        self.cell(4, 5.5, chr(149))
        self.multi_cell(0, 5.5, text)
        self.set_x(x)

    def code_block(self, text):
        self.set_font("Courier", "", 8)
        self.set_fill_color(245, 245, 245)
        for line in text.split("\n"):
            self.cell(0, 4.5, "  " + line, fill=True, new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 10)
        self.ln(2)

    def table(self, headers, rows, col_widths=None):
        if not col_widths:
            w = (self.w - 2 * self.l_margin) / len(headers)
            col_widths = [w] * len(headers)
        self.set_font("Helvetica", "B", 9)
        self.set_fill_color(30, 60, 120)
        self.set_text_color(255, 255, 255)
        for i, h in enumerate(headers):
            self.cell(col_widths[i], 7, h, border=1, fill=True)
        self.ln()
        self.set_font("Helvetica", "", 8)
        self.set_text_color(0, 0, 0)
        fill = False
        for row in rows:
            self.set_fill_color(248, 248, 248) if fill else self.set_fill_color(255, 255, 255)
            max_h = 7
            for i, cell in enumerate(row):
                x, y = self.get_x(), self.get_y()
                self.multi_cell(col_widths[i], 5, str(cell), border=1, fill=fill)
                self.set_xy(x + col_widths[i], y)
            self.ln(max_h)
            fill = not fill
        self.ln(3)


def build_pdf():
    pdf = SDD()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_margins(20, 20, 20)

    toc_entries = [
        (1, "Executive Summary"),
        (2, "Introduction & Scope"),
        (3, "System Overview & Goals"),
        (4, "Architecture"),
        (5, "Technology Stack"),
        (6, "User Roles & Access Control"),
        (7, "Data Model"),
        (8, "API Design"),
        (9, "Authentication & Security"),
        (10, "Real-Time Communication (WebSockets)"),
        (11, "Background Processing (Celery)"),
        (12, "Notification System"),
        (13, "Subscription & Payment (Paystack)"),
        (14, "External Integrations"),
        (15, "Core Shared Libraries"),
        (16, "Deployment Architecture"),
        (17, "Configuration & Environment"),
        (18, "Logging & Observability"),
        (19, "Key Business Flows"),
        (20, "Testing Strategy"),
        (21, "Non-Functional Requirements"),
        (22, "Known Limitations & Technical Debt"),
        (23, "Appendix"),
    ]

    pdf.cover_page()
    pdf.toc(toc_entries)

    # ── 1. Executive Summary ──────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("1. Executive Summary")
    pdf.body(
        "VettamHR Backend is a Django-based monolithic API platform that powers an Employee "
        "Reputation and Employment Management system targeted at the Nigerian market. The platform "
        "enables employers to onboard employees, manage employment records, conduct performance "
        "reviews, handle disputes, subscribe to tiered plans via Paystack, and communicate in "
        "real time. Employees can view their work history, raise disputes on reviews, and manage "
        "their profiles. Platform administrators oversee companies, employees, disputes, "
        "subscriptions, and support tickets through a dedicated admin API."
    )
    pdf.body(
        "The system is built as a single deployable unit served over ASGI (Daphne), combining "
        "RESTful HTTP APIs (Django REST Framework), WebSocket channels (Django Channels), and "
        "asynchronous background jobs (Celery). PostgreSQL provides persistent storage; Redis "
        "powers both the WebSocket channel layer and Celery message broker. Push notifications "
        "are delivered via Firebase Cloud Messaging (FCM)."
    )

    # ── 2. Introduction ─────────────────────────────────────────────────
    pdf.section_title("2. Introduction & Scope")
    pdf.subsection("2.1 Purpose")
    pdf.body(
        "This document describes the complete system design of the VettamHR Backend: architecture, "
        "components, data models, API surface, integrations, deployment topology, and operational "
        "concerns. It is intended for engineers, architects, DevOps, and stakeholders who need a "
        "single reference for how the platform is structured and how its parts interact."
    )
    pdf.subsection("2.2 Scope")
    pdf.bullet("In scope: All api/* Django apps, project configuration, Docker deployment, Celery tasks, WebSocket consumers, and third-party integrations.")
    pdf.bullet("Out of scope: Frontend applications (admin portal, mobile apps), infrastructure beyond docker-compose, and production cloud-specific IaC unless noted.")

    # ── 3. System Overview ────────────────────────────────────────────────
    pdf.section_title("3. System Overview & Goals")
    pdf.subsection("3.1 Platform Purpose")
    pdf.body(
        "VettamHR digitizes the employment reputation lifecycle: from employer registration and "
        "company setup, through employee onboarding and employment history tracking, to periodic "
        "performance reviews, dispute resolution, and subscription-based SaaS billing."
    )
    pdf.subsection("3.2 Primary Goals")
    pdf.bullet("Multi-role identity: same email can exist as employee, employer, and admin with distinct accounts.")
    pdf.bullet("Employer-centric company model with membership roles (owner, HR, manager).")
    pdf.bullet("Verifiable employment history and performance reviews linked to companies.")
    pdf.bullet("Dispute mediation workflow with admin involvement and real-time chat.")
    pdf.bullet("Tiered subscriptions (Free, Basic, Professional, Enterprise) with Paystack payments in NGN.")
    pdf.bullet("Unified in-app + push notification delivery for time-sensitive events.")
    pdf.bullet("Real-time 1:1 chat and broadcast messaging between platform users.")

    # ── 4. Architecture ───────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("4. Architecture")
    pdf.subsection("4.1 High-Level Architecture")
    pdf.body(
        "The backend follows a modular monolith pattern: one Django project (vettamhr) with "
        "multiple domain apps under api/. All apps share a single PostgreSQL database and are "
        "deployed together in one container image. Horizontal scaling would require shared Redis "
        "and PostgreSQL with multiple Daphne/Celery worker instances."
    )
    pdf.code_block(
        "+-------------+     HTTP / WebSocket     +------------------------------+\n"
        "|   Clients   | -----------------------> | Daphne (ASGI)                |\n"
        "| Web / Mobile|                          |  - DRF REST API  (/api/*)    |\n"
        "+-------------+                          |  - Channels WS   (ws/*)      |\n"
        "                                           +----------+-------------------+\n"
        "                                                      |\n"
        "              +-------------------+-------------------+-------------------+\n"
        "              v                   v                   v\n"
        "        PostgreSQL              Redis               Celery Workers\n"
        "     (ORM / migrations)   (channel layer +        (async tasks +\n"
        "                           message broker)          beat scheduler)\n"
        "              |                   |                   |\n"
        "              +-------------------+-------------------+\n"
        "                                  v\n"
        "                    Paystack | Firebase FCM | SMTP Email | Twilio (SMS)"
    )
    pdf.subsection("4.2 Application Modules")
    pdf.table(
        ["Module", "Responsibility"],
        [
            ["api.users", "Custom User model, profile endpoint"],
            ["api.jwtauth", "OTP, registration, login, JWT refresh/logout, password reset"],
            ["api.employees", "Employee profile, dashboard, bank details, disputes (employee view)"],
            ["api.companies", "Company, bank details, membership (data layer only)"],
            ["api.employment", "Employment records / work history"],
            ["api.reviews", "Performance reviews, review disputes"],
            ["api.employers", "Employer dashboard, employee management, reviews, offboarding"],
            ["api.disputes", "Dispute models, WebSocket consumers for admin mediation"],
            ["api.chat", "1:1 chat REST + WebSocket"],
            ["api.broadcast", "WebSocket broadcast / direct messaging"],
            ["api.notifications", "In-app notifications, FCM devices, Celery notification tasks"],
            ["api.support", "Support tickets and user feedback"],
            ["api.admins", "Admin portal API: companies, employees, disputes, analytics, staff"],
            ["api.subscriptions", "Plans, Paystack payments, webhooks, downgrade processing"],
            ["api.common", "Audit log model"],
            ["api.core", "Shared utilities (not a Django app): permissions, pagination, email, SMS"],
        ],
        [45, 145],
    )

    pdf.subsection("4.3 Request Flow (REST)")
    pdf.body(
        "HTTP requests enter through vettamhr.urls (prefix /api/ -> api.urls). DRF applies "
        "JWTAuthentication by default. Views use role-based permission classes (IsEmployee, "
        "IsEmployer, IsAdminUser, etc.). Responses are wrapped in a standardized envelope via "
        "GenericDotsViewSet / custom exception handler."
    )

    # ── 5. Technology Stack ─────────────────────────────────────────────
    pdf.section_title("5. Technology Stack")
    pdf.table(
        ["Layer", "Technology", "Version"],
        [
            ["Runtime", "Python", "3.12"],
            ["Web Framework", "Django", "5.2.13"],
            ["REST API", "Django REST Framework", "3.15.2"],
            ["Auth", "SimpleJWT + token blacklist", "5.4.0"],
            ["API Docs", "drf-yasg (Swagger/ReDoc)", "1.21.10"],
            ["ASGI Server", "Daphne", "4.1.2"],
            ["WebSockets", "Django Channels + channels-redis", "4.2.x"],
            ["Task Queue", "Celery + Redis", "5.4.0 / 5.2.1"],
            ["Database", "PostgreSQL (prod) / SQLite (dev fallback)", "16"],
            ["Cache / Broker", "Redis", "7"],
            ["Push Notifications", "firebase-admin, fcm-django", "6.6.0 / 2.0.0"],
            ["Payments", "Paystack REST API", "requests 2.31.0"],
            ["Email", "Django SMTP backend", "-"],
            ["SMS/WhatsApp", "Twilio", "9.4.6"],
            ["Image Processing", "Pillow", "11.1.0"],
            ["Containerization", "Docker + docker-compose", "-"],
            ["WSGI (alt)", "Gunicorn", "23.0.0"],
        ],
        [40, 90, 60],
    )

    # ── 6. Roles ─────────────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("6. User Roles & Access Control")
    pdf.subsection("6.1 Platform Roles")
    pdf.table(
        ["Role", "Description", "Primary API Prefix"],
        [
            ["Employee", "Individual worker with profile, work history, reviews", "/api/employee/"],
            ["Employer", "Company owner/member managing employees", "/api/employer/"],
            ["Admin", "Platform operator with RBAC sub-roles", "/api/admin/"],
        ],
        [30, 100, 60],
    )
    pdf.subsection("6.2 Admin Sub-Roles (RBAC)")
    pdf.table(
        ["Admin Role", "Capabilities"],
        [
            ["super_admin", "Full access: analytics, staff management, invitations, all modules"],
            ["admin", "Dashboard, companies, employees, disputes, support (no staff invite)"],
            ["dispute_manager", "Focused on dispute resolution and related chat"],
        ],
        [40, 150],
    )
    pdf.body(
        "AdminProfile.get_permissions() returns capability strings (dashboard, analytics, companies, "
        "staff, disputes, invitations, subscriptions, chat). Permission classes in api.admins.permissions "
        "enforce these at the view level."
    )
    pdf.subsection("6.3 Company Membership Roles")
    pdf.bullet("owner - Company creator with full employer capabilities")
    pdf.bullet("hr - HR team member")
    pdf.bullet("manager - Line manager")

    # ── 7. Data Model ───────────────────────────────────────────────────
    pdf.section_title("7. Data Model")
    pdf.subsection("7.1 Core Entities")
    pdf.body(
        "The data model centers on User (custom AUTH_USER_MODEL) with role-specific profiles. "
        "Companies are owned by Users and linked to employees through EmploymentRecord. "
        "PerformanceReview records are tied to employment. Disputes can reference reviews or "
        "work history. Each Company has a one-to-one CompanySubscription."
    )
    pdf.code_block(
        "User --1:1--> EmployeeProfile --1:1--> EmployeeBankDetail\n"
        "User --1:1--> AdminProfile\n"
        "User --1:N--> Company (owner_user)\n"
        "User --N:M--> Company (via CompanyMember)\n"
        "Company --1:1--> CompanyBankDetail\n"
        "Company --1:1--> CompanySubscription --> SubscriptionPlan\n"
        "EmployeeProfile --1:N--> EmploymentRecord <--N:1-- Company\n"
        "EmploymentRecord --1:N--> PerformanceReview --1:N--> ReviewComment\n"
        "EmployeeProfile + Company --1:N--> Dispute --1:N--> DisputeMessage\n"
        "User --1:N--> Notification | SupportTicket | ChatMessage"
    )

    pdf.subsection("7.2 Key Model Details")
    pdf.table(
        ["Model", "Table", "Notable Fields"],
        [
            ["User", "users", "email+role unique, username={email}_{role}, is_verified, is_notification_enabled"],
            ["OTP", "otp", "4-digit code, verification_token, timeout, type, role"],
            ["EmployeeProfile", "employee_profiles", "nin_number (unique), profile_picture, address fields"],
            ["Company", "companies", "registration_number, business_email (unique), is_active"],
            ["EmploymentRecord", "employment_records", "status, review_due_date, offboard_review"],
            ["PerformanceReview", "performance_reviews", "rating 1-5, category, is_visible"],
            ["Dispute", "disputes", "type, status, priority, resolved_by, final_decision"],
            ["Notification", "notifications", "notification_type (20+ types), data JSON, ref_id"],
            ["SubscriptionPlan", "subscription_plans", "plan_type, billing_interval, max_employees, price NGN"],
            ["CompanySubscription", "company_subscriptions", "Paystack codes, pending_downgrade_plan"],
            ["PaymentTransaction", "payment_transactions", "reference, amount, paystack_response JSON"],
        ],
        [45, 45, 100],
    )

    pdf.subsection("7.3 Migrations")
    pdf.body(
        "35 migration files across 14 apps. Schema evolves through Django migrations. "
        "Notable evolution: review_due_date on employment, pending downgrade fields on subscriptions, "
        "recipient_type on dispute messages, admin activity logs and invitation constraints."
    )

    # ── 8. API Design ─────────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("8. API Design")
    pdf.subsection("8.1 URL Structure")
    pdf.body("Root: /api/ (mounted from vettamhr.urls). Documentation at /swagger/, /redoc/.")
    pdf.code_block(
        "/api/auth/          -> jwtauth (OTP, register, login, token, logout, password)\n"
        "/api/users/         -> users (me/)\n"
        "/api/employee/      -> employees (dashboard, contact, bank, disputes)\n"
        "/api/employee/work-history/ -> employment\n"
        "/api/employee/reviews/      -> reviews\n"
        "/api/employer/      -> employers (dashboard, employees, reviews, disputes, bank)\n"
        "/api/chat/          -> chat (recent, history)\n"
        "/api/notifications/ -> notifications + FCM devices\n"
        "/api/support/       -> support (tickets, feedback)\n"
        "/api/admin/         -> admins (~40 endpoints)\n"
        "/api/subscriptions/ -> subscriptions (employer + admin + webhook)"
    )

    pdf.subsection("8.2 Auth Endpoints (/api/auth/)")
    pdf.table(
        ["Method", "Path", "Auth"],
        [
            ["POST", "otp/send/", "Public"],
            ["PATCH", "otp/verify/", "Public"],
            ["POST", "register/employee/", "Public"],
            ["POST", "register/employer/", "Public"],
            ["POST", "login/{employee|employer|admin}/", "Public"],
            ["POST", "token/refresh/", "Public"],
            ["POST", "logout/", "Authenticated"],
            ["PATCH", "password/", "Public (OTP-verified)"],
            ["PATCH", "password/change/", "Authenticated"],
        ],
        [25, 75, 40],
    )

    pdf.subsection("8.3 Employer Endpoints (selected)")
    pdf.table(
        ["Method", "Path", "Purpose"],
        [
            ["GET", "dashboard/", "Employer dashboard stats"],
            ["POST", "employees/lookup/", "Find employee by NIN/email"],
            ["POST", "employees/onboard/", "Onboard employee to company"],
            ["GET", "employees/", "List company employees"],
            ["POST", "employees/review/", "Create performance review"],
            ["PATCH", "employees/<id>/offboard/", "Offboard employee"],
            ["GET", "employees/disputes/", "List disputes"],
        ],
        [25, 75, 90],
    )

    pdf.subsection("8.4 Admin Endpoints (selected)")
    pdf.body(
        "Admin API groups: me, invitations (CRUD + accept by token), staff (list/deactivate/reactivate), "
        "dashboard, companies (CRUD + activate/deactivate + stats), employees (CRUD + reviews), "
        "disputes (list/resolve/urgent/messages), analytics (overview, companies, staff, disputes, "
        "subscriptions, revenue), activity-logs, support/tickets."
    )

    pdf.subsection("8.5 Subscription Endpoints")
    pdf.table(
        ["Method", "Path", "Auth"],
        [
            ["POST", "webhook/", "Public (Paystack HMAC)"],
            ["GET", "employer/plans/", "Public"],
            ["GET", "employer/subscription/", "Employer"],
            ["POST", "employer/subscription/upgrade/", "Employer"],
            ["POST", "employer/payments/initialize/", "Employer"],
            ["POST", "employer/payments/verify/", "Employer"],
            ["GET/POST", "admin/plans/", "Admin"],
            ["GET", "admin/transactions/", "Admin"],
        ],
        [25, 80, 35],
    )

    pdf.subsection("8.6 Response Format")
    pdf.body(
        "Standard success: { success: true, data: ... }. Errors via custom_exception_handler: "
        "{ key: 'validations', messages: { field: ['error'] } }. Pagination: { data: [...], "
        "pagination: { page, perPage, total, totalPages } }."
    )

    # ── 9. Security ─────────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("9. Authentication & Security")
    pdf.subsection("9.1 JWT Authentication")
    pdf.bullet("Access token lifetime: 1 day; Refresh token: 30 days")
    pdf.bullet("ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION enabled")
    pdf.bullet("Header: Authorization: Bearer <access_token>")
    pdf.bullet("Logout blacklists the refresh token")

    pdf.subsection("9.2 OTP Verification")
    pdf.body(
        "4-digit OTP sent via email for registration, password reset, and contact change flows. "
        "OTP records store identifier, code, verification_token (base64), timeout, type, and role. "
        "DEFAULT_OTP and IS_RANDOM_OTP env vars control dev vs production behavior."
    )

    pdf.subsection("9.3 WebSocket Authentication")
    pdf.body(
        "JWTAuthMiddleware (api.core.ws_middleware) validates JWT from Authorization header or "
        "?token= query parameter before routing to consumers."
    )

    pdf.subsection("9.4 Other Security Measures")
    pdf.bullet("CORS: configurable origins or CORS_ALLOW_ALL_ORIGINS for development")
    pdf.bullet("CSRF_TRUSTED_ORIGINS for cross-origin form posts")
    pdf.bullet("HAS_SSL: enables SECURE_SSL_REDIRECT and proxy SSL headers in production")
    pdf.bullet("Paystack webhook: HMAC-SHA512 signature verification")
    pdf.bullet("Password validators: Django default set (length, common, numeric, similarity)")
    pdf.bullet("PROTECT deletes on employment/review FKs to preserve audit trail")

    # ── 10. WebSockets ────────────────────────────────────────────────────
    pdf.section_title("10. Real-Time Communication (WebSockets)")
    pdf.subsection("10.1 ASGI Routing (vettamhr/asgi.py)")
    pdf.body(
        "ProtocolTypeRouter dispatches HTTP to Django ASGI app and WebSocket to "
        "JWTAuthMiddleware -> URLRouter combining chat, broadcast, and disputes routes."
    )
    pdf.table(
        ["WebSocket Path", "Consumer", "Purpose"],
        [
            ["ws/chat/<user_id>/", "Chat", "1:1 chat; room chat_{minId}-{maxId}; persists ChatMessage"],
            ["ws/broadcast/", "BroadcastConsumer", "User joins user_{id} group; direct messages"],
            ["ws/disputes/<id>/employee/", "DisputeAdminEmployeeChat", "Admin-employee dispute chat"],
            ["ws/disputes/<id>/employer/", "DisputeAdminEmployerChat", "Admin-employer dispute chat"],
        ],
        [55, 55, 80],
    )
    pdf.subsection("10.2 Channel Layer")
    pdf.body(
        "Redis-backed channels_redis.core.RedisChannelLayer. Configured via REDIS_HOST and "
        "REDIS_PORT environment variables. Used for group messaging and cross-process fan-out."
    )

    # ── 11. Celery ────────────────────────────────────────────────────────
    pdf.section_title("11. Background Processing (Celery)")
    pdf.subsection("11.1 Configuration")
    pdf.body(
        "Celery app in vettamhr/celery.py autodiscovers tasks from INSTALLED_APPS. "
        "Broker and result backend: Redis (CELERY_BROKER_URL, CELERY_RESULT_BACKEND). "
        "docker-compose runs celery_worker and celery_beat services."
    )
    pdf.subsection("11.2 Scheduled Tasks (Celery Beat)")
    pdf.table(
        ["Task", "Schedule", "Purpose"],
        [
            ["check_reviews_due", "Daily at REVIEW_DUE_HOUR (default 09:00 UTC)", "Notify employers of upcoming review due dates"],
            ["check_reviews_overdue", "Every REVIEW_OVERDUE_INTERVAL hours (default 2h)", "Notify overdue performance reviews"],
            ["check_subscriptions_expiring", "Daily at SUBSCRIPTION_EXPIRING_HOUR (default 08:00)", "Warn before subscription renewal"],
            ["process_pending_downgrades", "Daily at PENDING_DOWNGRADE_HOUR (default 01:00)", "Apply scheduled plan downgrades"],
        ],
        [55, 65, 70],
    )

    # ── 12. Notifications ─────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("12. Notification System")
    pdf.subsection("12.1 Architecture")
    pdf.body(
        "notify_user() in api.notifications.services is the central entry point. It creates an "
        "in-app Notification record and optionally sends FCM push to all active devices for the user. "
        "Respects user.is_notification_enabled. Badge count reflects unread notification count."
    )
    pdf.subsection("12.2 Notification Types")
    pdf.body(
        "Disputes: dispute_raised, dispute_responded, dispute_resolved. Reviews: review_due, "
        "review_pending, review_completed, review_overdue. Subscriptions: expiring, expired, "
        "upgraded, downgraded, cancelled. Employees: added, removed, history_updated. "
        "Admin: admin_action. System: system."
    )
    pdf.subsection("12.3 FCM Device Management")
    pdf.body(
        "fcm_django FCMDevice model exposed at /api/notifications/user/devices/. "
        "Firebase initialized at startup from FIREBASE_CREDENTIALS_PATH, .secrets/ fallback, "
        "or FIREBASE_CREDENTIALS_JSON env var."
    )

    # ── 13. Subscriptions ─────────────────────────────────────────────────
    pdf.section_title("13. Subscription & Payment (Paystack)")
    pdf.subsection("13.1 Plan Tiers")
    pdf.table(
        ["Plan Type", "Billing Intervals", "Key Constraint"],
        [
            ["Free", "-", "Auto-assigned on company creation (signal)"],
            ["Basic", "monthly, semi_annual, annual", "max_employees per plan"],
            ["Professional", "monthly, semi_annual, annual", "Higher limits + features JSON"],
            ["Enterprise", "monthly, semi_annual, annual", "Highest tier"],
        ],
        [40, 70, 80],
    )
    pdf.subsection("13.2 Payment Flow")
    pdf.body(
        "1. Employer selects plan -> POST payments/initialize/ creates Paystack transaction (amount in kobo). "
        "2. User completes payment on Paystack checkout. "
        "3. POST payments/verify/ confirms transaction and activates subscription. "
        "4. Paystack webhook (POST /api/subscriptions/webhook/) handles charge.success and subscription events asynchronously."
    )
    pdf.subsection("13.3 Downgrade Processing")
    pdf.body(
        "When downgrading, pending_downgrade_plan and scheduled_downgrade_date are set. "
        "Celery task process_pending_downgrades applies the downgrade at the scheduled date via "
        "subscriptions.services.downgrade.process_pending_downgrades()."
    )
    pdf.subsection("13.4 Subscription Statuses")
    pdf.body(
        "active, inactive, cancelled, suspended, expired, attention (payment failed)."
    )

    # ── 14. Integrations ──────────────────────────────────────────────────
    pdf.section_title("14. External Integrations")
    pdf.table(
        ["Service", "Module", "Usage"],
        [
            ["Paystack", "api.subscriptions.paystack", "Payments, subscriptions, webhooks (NGN)"],
            ["Firebase FCM", "api.notifications.services", "Mobile push notifications"],
            ["SMTP (Gmail)", "api.core.sendmail", "OTP emails, welcome emails, invitations"],
            ["Twilio", "api.core.sendsms", "SMS/WhatsApp (wired, OTP currently email-only)"],
            ["Elasticsearch", "api.core.mixin", "Scaffold only - not actively used"],
            ["django-allauth", "settings INSTALLED_APPS", "Installed; primary auth is custom JWT"],
        ],
        [35, 55, 100],
    )

    # ── 15. Core Libraries ────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("15. Core Shared Libraries (api.core)")
    pdf.table(
        ["File", "Purpose"],
        [
            ["permission.py", "IsEmployee, IsEmployer, IsAdmin, IsEmployeeOrEmployer"],
            ["mixin.py", "GenericDotsViewSet, DotsModelViewSet, ElasticModelViewSet (unused)"],
            ["pagination.py", "CustomPagination with perPage/page"],
            ["utils.py", "custom_exception_handler, verify_otp"],
            ["helper.py", "SuccessResponse, ErrorResponse envelopes"],
            ["sendmail.py", "Async email sending for OTP and welcome"],
            ["sendsms.py", "TwilioService for SMS/WhatsApp"],
            ["otp_helper.py", "OTP type constants and send channel logic"],
            ["ws_middleware.py", "JWTAuthMiddleware for WebSocket auth"],
            ["models.py", "BaseModel, abstract mixins, response message classes"],
        ],
        [45, 145],
    )

    # ── 16. Deployment ──────────────────────────────────────────────────
    pdf.section_title("16. Deployment Architecture")
    pdf.subsection("16.1 Docker Services (docker-compose.yml)")
    pdf.table(
        ["Service", "Image/Build", "Purpose"],
        [
            ["db", "postgres:16-alpine", "PostgreSQL database with persistent volume"],
            ["redis", "redis:7-alpine", "Channel layer + Celery broker (host port 6380:6379)"],
            ["web", "Dockerfile build", "migrate, collectstatic, daphne on port 8000"],
            ["celery_worker", "Dockerfile build", "Async task execution"],
            ["celery_beat", "Dockerfile build", "Scheduled task dispatch"],
        ],
        [40, 55, 95],
    )
    pdf.subsection("16.2 Web Container Startup")
    pdf.code_block(
        "python manage.py migrate --noinput\n"
        "python manage.py collectstatic --noinput\n"
        "daphne -b 0.0.0.0 -p 8000 vettamhr.asgi:application"
    )
    pdf.subsection("16.3 Dockerfile")
    pdf.body(
        "Python 3.12-slim base. Installs requirements.txt, copies project. Exposes port 8000. "
        "PYTHONDONTWRITEBYTECODE and PYTHONUNBUFFERED set for container best practices."
    )
    pdf.subsection("16.4 Volumes & Persistence")
    pdf.bullet("postgres_data: PostgreSQL data directory")
    pdf.bullet("Project mount (.:/app) for development hot-reload")
    pdf.bullet("media/ and staticfiles/ for uploaded files and collected static assets")

    # ── 17. Configuration ───────────────────────────────────────────────
    pdf.section_title("17. Configuration & Environment")
    pdf.body("Configuration via .env file loaded by python-dotenv in settings.py. Key variables:")
    pdf.table(
        ["Category", "Variables"],
        [
            ["Django", "SECRET_KEY, DEBUG, ALLOWED_HOSTS, APP_PORT"],
            ["Database", "DB_ENGINE, DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT"],
            ["JWT/OTP", "DEFAULT_OTP, IS_OTP_RANDOM"],
            ["Email", "EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD"],
            ["CORS/CSRF", "CORS_ALLOWED_ORIGINS, CORS_ALLOW_ALL_ORIGINS, CSRF_TRUSTED_ORIGINS"],
            ["Redis/Celery", "REDIS_HOST, REDIS_PORT, CELERY_BROKER_URL, CELERY_RESULT_BACKEND"],
            ["Firebase", "FIREBASE_CREDENTIALS_PATH, FIREBASE_CREDENTIALS_JSON"],
            ["Paystack", "PAYSTACK_SECRET_KEY, PAYSTACK_PUBLIC_KEY, PAYSTACK_WEBHOOK_ENDPOINT"],
            ["URLs", "BASE_URL, FRONTEND_URL"],
            ["Reviews", "REVIEW_DUE_MONTHS, REVIEW_DUE_SOON_DAYS, REVIEW_DUE_HOUR, REVIEW_OVERDUE_INTERVAL"],
            ["SSL", "HAS_SSL"],
        ],
        [40, 150],
    )
    pdf.body(
        "Docker-compose overrides DB_HOST=db and REDIS_HOST=redis for container networking. "
        "Local development may use DB_HOST=127.0.0.1 and Redis on port 6380."
    )

    # ── 18. Logging ─────────────────────────────────────────────────────
    pdf.section_title("18. Logging & Observability")
    pdf.body(
        "LOGGING config writes to console (DEBUG) and rotating file handler (logs/django.log, "
        "15MB max, 10 backups). Dedicated logger for api.subscriptions at DEBUG level. "
        "Swagger/ReDoc available for API exploration. No APM or metrics integration in codebase."
    )

    # ── 19. Business Flows ──────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("19. Key Business Flows")

    pdf.subsection("19.1 Employee Registration")
    pdf.body(
        "POST otp/send (email) -> PATCH otp/verify -> POST register/employee with verification_token "
        "-> User + EmployeeProfile created -> Welcome email with credentials (async thread)."
    )

    pdf.subsection("19.2 Employer Registration")
    pdf.body(
        "Validate business email -> OTP verify -> register/employer creates User, Company, "
        "CompanyMember (owner), and Free CompanySubscription via signal."
    )

    pdf.subsection("19.3 Employee Onboarding")
    pdf.body(
        "Employer lookups employee -> POST employees/onboard creates EmploymentRecord (active) "
        "with review_due_date computed from REVIEW_DUE_MONTHS. Subscription max_employees enforced."
    )

    pdf.subsection("19.4 Performance Review Cycle")
    pdf.body(
        "Employer creates review via POST employees/review/. Celery checks review_due_date daily "
        "and every 2 hours for overdue. Notifications sent to employer. Employee can view reviews "
        "and raise dispute via POST reviews/<id>/dispute/."
    )

    pdf.subsection("19.5 Dispute Resolution")
    pdf.body(
        "Employee raises dispute -> status=open -> Admin investigates via REST + WebSocket chat "
        "(separate channels for employee and employer) -> Admin resolves with final_decision -> "
        "Notifications to parties."
    )

    pdf.subsection("19.6 Subscription Upgrade")
    pdf.body(
        "Employer views plans -> initialize payment -> Paystack checkout -> verify or webhook -> "
        "CompanySubscription updated, PaymentTransaction recorded, SubscriptionHistory logged."
    )

    pdf.subsection("19.7 Admin Invitation")
    pdf.body(
        "Super admin creates invitation with email and admin_role -> Email with UUID token link "
        "(FRONTEND_URL) -> POST invitations/<token>/accept/ creates AdminProfile and User."
    )

    # ── 20. Testing ───────────────────────────────────────────────────────
    pdf.section_title("20. Testing Strategy")
    pdf.table(
        ["Test File", "Coverage"],
        [
            ["api/notifications/tests.py", "notify_user service, API endpoints, Celery tasks (FCM mocked)"],
            ["api/subscriptions/tests.py", "Plan fixtures, payment API, plan updates, integration"],
            ["api/broadcast/tests.py", "BroadcastConsumer WebSocket tests"],
            ["api/jwtauth/tests.py", "Stub (empty)"],
            ["api/users/tests.py", "Stub (empty)"],
            ["api/chat/tests.py", "Stub (empty)"],
        ],
        [60, 130],
    )
    pdf.body(
        "Management commands: test_notification_flow, create_dummy_notifications, "
        "create_superadmin, process_pending_downgrades."
    )

    # ── 21. NFRs ──────────────────────────────────────────────────────────
    pdf.section_title("21. Non-Functional Requirements")
    pdf.bullet("Availability: docker-compose restart policies (unless-stopped) on all services")
    pdf.bullet("Scalability: Stateless web workers behind load balancer; shared Redis + PostgreSQL required")
    pdf.bullet("Security: JWT + OTP, role-based access, webhook signature verification")
    pdf.bullet("Localization: en-us, UTC timezone, NGN currency for billing")
    pdf.bullet("Performance: DB indexes on notifications (user, is_read, type); pagination on list endpoints")
    pdf.bullet("Maintainability: Modular Django apps per domain; shared api.core utilities")

    # ── 22. Tech Debt ─────────────────────────────────────────────────────
    pdf.section_title("22. Known Limitations & Technical Debt")
    pdf.bullet("disputes/views.py DisputeAdminViewSet not mounted in URLconf")
    pdf.bullet("employees/signals.py references EmployeeProfile.company which does not exist on model")
    pdf.bullet("PlatformMiddleware references non-existent api.google_recaptcha; not in MIDDLEWARE")
    pdf.bullet("Elasticsearch DSL mixin scaffolded but no active search indices or endpoints")
    pdf.bullet("Twilio env vars (TWILIO_*) not defined in settings.py; OTP path uses email only")
    pdf.bullet("broadcast app is WebSocket-only with no REST surface")
    pdf.bullet("companies and common apps have no direct REST API (consumed via employers/admins)")
    pdf.bullet("Test coverage gaps in jwtauth, users, chat modules")

    # ── 23. Appendix ──────────────────────────────────────────────────────
    pdf.add_page()
    pdf.section_title("23. Appendix")
    pdf.subsection("23.1 INSTALLED_APPS")
    pdf.body(
        "daphne, django.contrib.*, corsheaders, channels, rest_framework, simplejwt, "
        "django_filters, drf_yasg, allauth, fcm_django, and all api.* local apps."
    )
    pdf.subsection("23.2 Middleware Stack")
    pdf.body(
        "SecurityMiddleware, SessionMiddleware, CorsMiddleware, CommonMiddleware, CsrfViewMiddleware, "
        "AuthenticationMiddleware, MessageMiddleware, XFrameOptionsMiddleware, AccountMiddleware."
    )
    pdf.subsection("23.3 API Documentation URLs")
    pdf.bullet("/swagger/ - Swagger UI")
    pdf.bullet("/redoc/ - ReDoc")
    pdf.bullet("/swagger.json - OpenAPI schema JSON")
    pdf.subsection("23.4 Project File Structure (summary)")
    pdf.code_block(
        "VettamHR-Backend/\n"
        "  manage.py\n"
        "  requirements.txt\n"
        "  Dockerfile\n"
        "  docker-compose.yml\n"
        "  .env\n"
        "  vettamhr/          # settings, urls, asgi, wsgi, celery\n"
        "  api/               # domain apps + core utilities\n"
        "  templates/         # email HTML templates\n"
        "  logs/              # rotating django.log\n"
        "  media/             # uploaded files\n"
        "  static/            # static assets\n"
        "  .secrets/          # Firebase credentials (local)"
    )
    pdf.subsection("23.5 Document Revision History")
    pdf.table(
        ["Version", "Date", "Author", "Changes"],
        [
            ["1.0", date.today().isoformat(), "System Analysis", "Initial comprehensive SDD from codebase review"],
        ],
        [20, 35, 45, 90],
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf.output(str(OUTPUT_FILE))
    return OUTPUT_FILE


if __name__ == "__main__":
    path = build_pdf()
    print(f"Generated: {path}")
