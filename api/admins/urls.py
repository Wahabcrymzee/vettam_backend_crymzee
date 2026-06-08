from django.urls import path

from api.admins.views import auth, invitations, dashboard, companies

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
]