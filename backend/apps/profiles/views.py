from rest_framework.generics import RetrieveUpdateAPIView
from apps.common.permissions import AuthenticatedPermission
from apps.profiles.models import UserProfile
from apps.profiles.serializers import UserProfileSerializer


class MyProfileView(RetrieveUpdateAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [AuthenticatedPermission]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        profile, _ = UserProfile.objects.get_or_create(user=self.request.user)
        return profile
