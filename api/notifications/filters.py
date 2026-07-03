from django_filters import CharFilter, FilterSet

from api.notifications.models import Notification


class NotificationFilterSet(FilterSet):
    notification_type__in = CharFilter(method="filter_notification_type_in")

    class Meta:
        model = Notification
        fields = ["is_read", "notification_type", "is_priority", "notification_type__in"]

    def filter_notification_type_in(self, queryset, name, value):
        if not value:
            return queryset

        notification_types = [item.strip() for item in value.split(",") if item.strip()]
        if not notification_types:
            return queryset

        return queryset.filter(notification_type__in=notification_types)
