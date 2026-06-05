from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from api.jwtauth import views

router = DefaultRouter()
router.register("otp", views.OTPViewSet, basename="otp")

urlpatterns = [
    path("", include(router.urls)),
    # Registration
    path("register/employee/", views.EmployeeRegistrationViewSet.as_view({"post": "create"}), name="employee-register"),
    path(
        "register/employer/validate-business-email/",
        views.ValidateEmployerBusinessEmailViewSet.as_view({"post": "create"}),
        name="employer-validate-business-email",
    ),
    path("register/employer/", views.EmployerRegistrationViewSet.as_view({"post": "create"}), name="employer-register"),
    # Login
    path("login/employee/", views.EmployeeLoginViewSet.as_view(), name="employee-login"),
    path("login/employer/", views.EmployerLoginViewSet.as_view(), name="employer-login"),
    path("login/admin/", views.AdminLoginViewSet.as_view(), name="admin-login"),
    # Token
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    # Logout
    path("logout/", views.UserLogout.as_view(), name="user-logout"),
    # Password
    path("password/", views.PasswordResetView.as_view({"patch": "reset_password"}), name="password-reset"),
    path("password/change/", views.PasswordResetView.as_view({"patch": "change_password"}), name="password-change"),
]
