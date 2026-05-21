from django.urls import path

from api.reviews import views

urlpatterns = [
    path("", views.PerformanceReviewListViewSet.as_view({"get": "list"}), name="performance-reviews"),
    path("disputes/", views.EmployeeDisputeListViewSet.as_view({"get": "list"}), name="employee-disputes"),
    path("<int:review_id>/dispute/", views.RaiseDisputeViewSet.as_view({"post": "create"}), name="raise-dispute"),
]
