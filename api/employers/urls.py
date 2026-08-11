from django.urls import path

from api.employers import views

urlpatterns = [
    path("dashboard/", views.EmployerDashboardViewSet.as_view({"get": "retrieve"}), name="employer-dashboard"),
    path("employees/lookup/", views.EmployeeLookupViewSet.as_view({"post": "create"}), name="employer-employee-lookup"),
    path("employees/add/", views.EmployerManageEmployeeViewSet.as_view({"post": "create"}), name="employer-add-employee"),
    path("employees/onboard/", views.OnboardEmployeeViewSet.as_view({"post": "create"}), name="employer-onboard-employee"),
    path("employees/", views.EmployerEmployeeViewSet.as_view({"get": "list"}), name="employer-employee-list"),
    path("employees/review-status/", views.EmployeeReviewStatusViewSet.as_view({"get": "list"}), name="employer-employee-review-status"),
    path("employees/review/", views.EmployerCreateReviewViewSet.as_view({"post": "create"}), name="employer-create-review"),
    path("employees/disputes/", views.EmployerDisputeListViewSet.as_view({"get": "list"}), name="employer-disputes"),
    path("disputes/<int:pk>/messages/", views.EmployerDisputeListViewSet.as_view({"get": "messages"}), name="employer-dispute-messages"),
    path("employees/<int:pk>/offboard/", views.EmployerEmployeeViewSet.as_view({"patch": "offboard"}), name="employer-offboard-employee"),
    path("employees/<int:pk>/detail/", views.EmployerEmployeeViewSet.as_view({"get": "retrieve_detail"}), name="employer-employee-detail"),
    path("employees/<int:pk>/employment-history/", views.EmployerEmployeeViewSet.as_view({"get": "employment_history"}), name="employer-employee-employment-history"),
    path("bank-details/", views.EmployerBankDetailViewSet.as_view({"get": "retrieve"}), name="employer-bank-details"),
]
