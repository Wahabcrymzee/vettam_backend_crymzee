from django.contrib.auth import get_user_model
from rest_framework.permissions import IsAuthenticated

from api.core import helper
from api.core.mixin import GenericDotsViewSet, RetrieveDotsModelMixin
from api.users.serializers import ReturnUserSerializer, UpdateProfilePictureSerializer

User = get_user_model()


class MeViewSet(GenericDotsViewSet, RetrieveDotsModelMixin):
    serializer_class = ReturnUserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def partial_update(self, request, *args, **kwargs):
        serializer = UpdateProfilePictureSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        employee_profile = getattr(request.user, "employee_profile", None)
        if employee_profile is None:
            return helper.ErrorResponse("Profile picture can only be updated for employee accounts.")

        employee_profile.profile_picture = serializer.validated_data["profile_picture"]
        employee_profile.save(update_fields=["profile_picture"])

        return helper.SuccessResponse(
            ReturnUserSerializer(request.user, context={"request": request}).data
        )
