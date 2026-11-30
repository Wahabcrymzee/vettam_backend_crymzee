from django.urls import path

from api.admins.views import auth, invitations, dashboard, companies, employees, disputes, activity_logs, analytics, support, rejoin_requests

urlpatterns = [
    # Authentication & Profile
    path("me/", auth.AdminMeViewSet.as_view({"get": "retrieve"}), name="admin-me"),
    
    # Admin Invitations
    path(
        "invitations/", 
        invitations.AdminInvitationViewSet.as_view({"get": "list", "post": "create"}), 
        name="admin-invitations"
    ),
    path(
        "invitations/<int:pk>/", 
        invitations.AdminInvitationViewSet.as_view({"delete": "destroy"}), 
        name="admin-invitation-detail"
    ),
    path(
        "invitations/<int:pk>/resend/", 
        invitations.AdminInvitationViewSet.as_view({"post": "resend"}), 
        name="admin-invitation-resend"
    ),
    path(
        "invitations/<uuid:token>/accept/", 
        invitations.AcceptInvitationViewSet.as_view({"post": "create"}), 
        name="admin-invitation-accept"
    ),
    
    # Admin Staff Management
    path(
        "staff/", 
        invitations.AdminStaffViewSet.as_view({"get": "list"}), 
        name="admin-staff"
    ),
    path(
        "staff/<int:pk>/deactivate/", 
        invitations.AdminStaffViewSet.as_view({"patch": "deactivate"}), 
        name="admin-staff-deactivate"
    ),
    path(
        "staff/<int:pk>/reactivate/", 
        invitations.AdminStaffViewSet.as_view({"patch": "reactivate"}), 
        name="admin-staff-reactivate"
    ),
    
    # Dashboard
    path(
        "dashboard/", 
        dashboard.AdminDashboardViewSet.as_view({"get": "retrieve"}), 
        name="admin-dashboard"
    ),
    
    # Company Management
    path(
        "companies/", 
        companies.AdminCompanyViewSet.as_view({"get": "list"}), 
        name="admin-companies"
    ),
    path(
        "companies/stats/", 
        companies.AdminCompanyViewSet.as_view({"get": "stats"}), 
        name="admin-companies-stats"
    ),
    path(
        "companies/<int:pk>/", 
        companies.AdminCompanyViewSet.as_view({
            "get": "retrieve", 
            "patch": "partial_update", 
            "delete": "destroy"
        }), 
        name="admin-company-detail"
    ),
    path(
        "companies/<int:pk>/activate/", 
        companies.AdminCompanyViewSet.as_view({"patch": "activate"}), 
        name="admin-company-activate"
    ),
    path(
        "companies/<int:pk>/deactivate/", 
        companies.AdminCompanyViewSet.as_view({"patch": "deactivate"}), 
        name="admin-company-deactivate"
    ),
    
    # Employee Management
    path(
        "employees/",
        employees.AdminEmployeeViewSet.as_view({"get": "list"}),
        name="admin-employees"
    ),
    path(
        "employees/stats/",
        employees.AdminEmployeeViewSet.as_view({"get": "stats"}),
        name="admin-employees-stats"
    ),
    path(
        "employees/<int:pk>/",
        employees.AdminEmployeeViewSet.as_view({
            "get": "retrieve",
            "patch": "partial_update"
        }),
        name="admin-employee-detail"
    ),
    path(
        "employees/<int:pk>/activate/",
        employees.AdminEmployeeViewSet.as_view({"patch": "activate"}),
        name="admin-employee-activate"
    ),
    path(
        "employees/<int:pk>/deactivate/",
        employees.AdminEmployeeViewSet.as_view({"patch": "deactivate"}),
        name="admin-employee-deactivate"
    ),
    path(
        "employees/<int:pk>/reviews/",
        employees.AdminEmployeeViewSet.as_view({"get": "reviews"}),
        name="admin-employee-reviews"
    ),
    
    # Dispute Management
    path(
        "disputes/",
        disputes.AdminDisputeViewSet.as_view({"get": "list"}),
        name="admin-disputes"
    ),
    path(
        "disputes/stats/",
        disputes.AdminDisputeViewSet.as_view({"get": "stats"}),
        name="admin-disputes-stats"
    ),
    path(
        "disputes/closed/",
        disputes.AdminDisputeViewSet.as_view({"get": "closed"}),
        name="admin-disputes-closed"
    ),
    path(
        "disputes/<int:pk>/",
        disputes.AdminDisputeViewSet.as_view({
            "get": "retrieve",
            "patch": "partial_update"
        }),
        name="admin-dispute-detail"
    ),
    path(
        "disputes/<int:pk>/resolve/",
        disputes.AdminDisputeViewSet.as_view({"post": "resolve"}),
        name="admin-dispute-resolve"
    ),
    path(
        "disputes/<int:pk>/urgent/",
        disputes.AdminDisputeViewSet.as_view({"patch": "urgent"}),
        name="admin-dispute-urgent"
    ),
    
    # Analytics (Admin + Super Admin only)
    path(
        "analytics/overview/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "overview"}),
        name="admin-analytics-overview"
    ),
    path(
        "analytics/companies/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "companies"}),
        name="admin-analytics-companies"
    ),
    path(
        "analytics/staff/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "staff"}),
        name="admin-analytics-staff"
    ),
    path(
        "analytics/disputes/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "disputes"}),
        name="admin-analytics-disputes"
    ),
    path(
        "analytics/subscriptions/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "subscriptions"}),
        name="admin-analytics-subscriptions"
    ),
    path(
        "analytics/revenue/",
        analytics.AdminAnalyticsViewSet.as_view({"get": "revenue"}),
        name="admin-analytics-revenue"
    ),

    # Activity Logs (Admin + Super Admin only)
    path(
        "activity-logs/",
        activity_logs.AdminActivityLogViewSet.as_view({"get": "list"}),
        name="admin-activity-logs"
    ),

    # Dispute Messages
    path(
        "disputes/<int:dispute_pk>/messages/",
        disputes.AdminDisputeMessageViewSet.as_view({
            "get": "list",
            "post": "create"
        }),
        name="admin-dispute-messages"
    ),

    # Support Tickets Management
    path(
        "support/tickets/",
        support.AdminSupportTicketViewSet.as_view({"get": "list"}),
        name="admin-support-tickets"
    ),
    path(
        "support/tickets/stats/",
        support.AdminSupportTicketViewSet.as_view({"get": "stats"}),
        name="admin-support-tickets-stats"
    ),
    path(
        "support/tickets/<int:pk>/",
        support.AdminSupportTicketViewSet.as_view({
            "get": "retrieve",
            "patch": "partial_update"
        }),
        name="admin-support-ticket-detail"
    ),
    path(
        "support/tickets/<int:pk>/close/",
        support.AdminSupportTicketViewSet.as_view({"post": "close"}),
        name="admin-support-ticket-close"
    ),

    # Employee rejoin requests (closed accounts)
    path(
        "rejoin-requests/",
        rejoin_requests.AdminRejoinRequestViewSet.as_view({"get": "list"}),
        name="admin-rejoin-requests"
    ),
    path(
        "rejoin-requests/<int:pk>/",
        rejoin_requests.AdminRejoinRequestViewSet.as_view({"get": "retrieve"}),
        name="admin-rejoin-request-detail"
    ),
    path(
        "rejoin-requests/<int:pk>/approve/",
        rejoin_requests.AdminRejoinRequestViewSet.as_view({"post": "approve"}),
        name="admin-rejoin-request-approve"
    ),
    path(
        "rejoin-requests/<int:pk>/reject/",
        rejoin_requests.AdminRejoinRequestViewSet.as_view({"post": "reject"}),
        name="admin-rejoin-request-reject"
    ),
]
