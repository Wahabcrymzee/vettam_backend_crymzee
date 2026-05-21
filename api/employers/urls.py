from django.urls import path

from api.employers import views

urlpatterns = [
    path("employees/add/", views.EmployerManageEmployeeViewSet.as_view({"post": "create"}), name="employer-add-employee"),
    path("employees/onboard/", views.OnboardEmployeeViewSet.as_view({"post": "create"}), name="employer-onboard-employee"),
    path("employees/", views.EmployerEmployeeViewSet.as_view({"get": "list"}), name="employer-employee-list"),
    path("employees/<int:pk>/offboard/", views.EmployerEmployeeViewSet.as_view({"patch": "offboard"}), name="employer-offboard-employee"),
    path("employees/<int:pk>/detail/", views.EmployerEmployeeViewSet.as_view({"get": "retrieve_detail"}), name="employer-employee-detail"),
    path("employees/review/", views.EmployerCreateReviewViewSet.as_view({"post": "create"}), name="employer-create-review"),
]
