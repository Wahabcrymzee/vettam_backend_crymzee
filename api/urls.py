from django.urls import include, path

urlpatterns = [
    path("auth/", include("api.jwtauth.urls")),
    path("users/", include("api.users.urls")),
    path("employee/", include("api.employees.urls")),
    path("employee/work-history/", include("api.employment.urls")),
    path("employee/reviews/", include("api.reviews.urls")),
    path("employer/", include("api.employers.urls")),
    path("chat/", include("api.chat.urls")),
    path("notifications/", include("api.notifications.urls")),
    path("support/", include("api.support.urls")),
    path("admin/", include("api.admins.urls")),
    path("subscriptions/", include("api.subscriptions.urls")),
]
