from django.urls import path

from apps.referrals.views import ReferralListView

urlpatterns = [
    path('referrals/', ReferralListView.as_view(), name='referral-list'),
]
