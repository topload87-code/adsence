from django.urls import path

from apps.policies.views import PolicyAcceptanceCreateView, PolicyDetailView

urlpatterns = [
    path('policies/<slug:policy_type>/', PolicyDetailView.as_view(), name='policy-detail'),
    path('policy-acceptances/', PolicyAcceptanceCreateView.as_view(), name='policy-acceptance-create'),
]
