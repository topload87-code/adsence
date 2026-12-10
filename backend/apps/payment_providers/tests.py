from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.payment_providers.models import PaymentProvider


@override_settings(SANDBOX_ONLY=True)
class PaymentProviderListTests(TestCase):
    def test_sandbox_provider_is_not_exposed_as_an_available_payment_method(self):
        PaymentProvider.objects.create(
            code='sandbox-only-provider',
            display_name='Sandbox only',
            enabled=True,
            mode=PaymentProvider.Mode.SANDBOX,
            supported_currencies=['USD'],
        )

        response = APIClient().get('/api/v1/payment-providers/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])
