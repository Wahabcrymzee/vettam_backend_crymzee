from django.contrib.auth import get_user_model
from rest_framework.permissions import IsAuthenticated

from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin
from api.users.serializers import ReturnUserSerializer

User = get_user_model()


class MeViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    serializer_class = ReturnUserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user
