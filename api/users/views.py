from django.contrib.auth import get_user_model
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin
from api.users.serializers import (
    ReturnUserSerializer,
    UpdateMeSerializer,
    UpdateProfilePictureSerializer,
)

User = get_user_model()


class MeViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    serializer_class = ReturnUserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def partial_update(self, request, *args, **kwargs):
        employee_profile = getattr(request.user, "employee_profile", None)
        if request.user.role == User.Role.EMPLOYEE and employee_profile is not None:
            serializer = UpdateMeSerializer(instance=request.user, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        else:
            serializer = UpdateProfilePictureSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            if employee_profile is None:
                raise PermissionDenied("Profile picture can only be updated for employee accounts.")

            employee_profile.profile_picture = serializer.validated_data["profile_picture"]
            employee_profile.save(update_fields=["profile_picture"])

        return helper.SuccessResponse(
            ReturnUserSerializer(request.user, context={"request": request}).data
        )
