from django.urls import path

from api.employees import views

urlpatterns = [
    path("dashboard/", views.EmployeeDashboardViewSet.as_view({"get": "retrieve"}), name="employee-dashboard"),
    # Contact info updates
    path("contact/email/request/", views.EmployeeContactViewSet.as_view({"post": "request_email_change"}), name="employee-email-request"),
    path("contact/email/confirm/", views.EmployeeContactViewSet.as_view({"patch": "confirm_email_change"}), name="employee-email-confirm"),
    path("contact/phone/", views.EmployeeContactViewSet.as_view({"patch": "update_phone"}), name="employee-phone-update"),
    # Account closure (soft delete)
    path("account/delete/preview/", views.EmployeeAccountDeletionViewSet.as_view({"get": "preview"}), name="employee-account-delete-preview"),
    path("account/delete/", views.EmployeeAccountDeletionViewSet.as_view({"post": "delete_account"}), name="employee-account-delete"),
    # Bank details
    path("bank-details/", views.BankDetailViewSet.as_view({"get": "retrieve", "patch": "partial_update"}), name="employee-bank-details"),
    # Disputes
    path("disputes/", views.EmployeeDisputeViewSet.as_view({"get": "list"}), name="employee-disputes"),
    path("disputes/<int:pk>/", views.EmployeeDisputeViewSet.as_view({"get": "retrieve"}), name="employee-dispute-detail"),
    path("disputes/<int:pk>/messages/", views.EmployeeDisputeViewSet.as_view({"get": "messages"}), name="employee-dispute-messages"),
]
