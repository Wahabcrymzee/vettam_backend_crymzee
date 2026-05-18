from django.urls import path

from api.users import views

urlpatterns = [
    path("me/", views.MeViewSet.as_view({"get": "retrieve", "patch": "partial_update"}), name="user-me"),
]
