from rest_framework.response import Response
from rest_framework.views import APIView

from django.conf import settings
from apps.common.exceptions import ConfigurationUnavailable
from apps.payment_providers.models import PaymentProvider


class PaymentProviderListView(APIView):
    permission_classes = []

    def get(self, request):
        providers = PaymentProvider.objects.filter(enabled=True)
        if settings.SANDBOX_ONLY:
            providers = providers.none()
        else:
            providers = providers.filter(mode=PaymentProvider.Mode.LIVE)
        providers = providers.order_by('display_name')
        return Response([
            {
                'code': provider.code,
                'display_name': provider.display_name,
                'mode': provider.mode,
                'supported_currencies': provider.supported_currencies,
            }
            for provider in providers
        ])


class ProviderWebhookView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request, provider_code):
        raise ConfigurationUnavailable(
            f'No verified webhook adapter is configured for provider "{provider_code}".'
        )
