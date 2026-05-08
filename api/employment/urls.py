from django.urls import path

from api.employment import views

urlpatterns = [
    path("", views.WorkHistoryViewSet.as_view({"get": "list"}), name="work-history"),
]
