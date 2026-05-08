from django.urls import path

from api.reviews import views

urlpatterns = [
    path("", views.PerformanceReviewListViewSet.as_view({"get": "list"}), name="performance-reviews"),
]
