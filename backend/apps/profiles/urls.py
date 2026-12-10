from django.urls import path

from apps.profiles.views import MyProfileView

urlpatterns = [
    path('profiles/me/', MyProfileView.as_view(), name='profile-me'),
]
