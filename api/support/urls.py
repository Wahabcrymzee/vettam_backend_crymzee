from django.urls import path

from api.support import views

urlpatterns = [
    path(
        "tickets/",
        views.SupportTicketViewSet.as_view({"get": "list", "post": "create"}),
        name="support-tickets",
    ),
    path(
        "feedback/",
        views.FeedbackViewSet.as_view({"post": "create"}),
        name="support-feedback",
    ),
]
