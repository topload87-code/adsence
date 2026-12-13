from django.urls import path

from apps.payment_providers.views import PaymentProviderListView, ProviderWebhookView

urlpatterns = [
    path('payment-providers/', PaymentProviderListView.as_view(), name='payment-provider-list'),
    path('providers/<slug:provider_code>/webhooks/', ProviderWebhookView.as_view(), name='provider-webhook'),
]
