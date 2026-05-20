from django.urls import include, path

urlpatterns = [
    path("auth/", include("api.jwtauth.urls")),
    path("users/", include("api.users.urls")),
    path("employee/", include("api.employees.urls")),
    path("employee/work-history/", include("api.employment.urls")),
    path("employee/reviews/", include("api.reviews.urls")),
    path("employer/", include("api.employers.urls")),
]
