import json
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from urllib.error import URLError

from django.core.cache import cache
from django.test import TestCase, override_settings, skipUnlessDBFeature
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.deposits.models import DepositRequest
from apps.payment_providers.models import PaymentAttempt, PaymentProvider
from apps.wallet.models import IdempotencyRecord, Wallet
from apps.wallet.models import LedgerAccount
from apps.wallet.services import account_balance, ensure_wallet


class DepositConfigurationTests(TestCase):
    def test_legacy_provider_deposit_request_is_rejected_without_financial_records(self):
        user = User.objects.create_user(
            email='deposit@example.com',
            password='StrongPassphrase#2026',
            first_name='Deposit',
            last_name='User',
        )
        provider = PaymentProvider.objects.create(
            code='sandbox-bank',
            display_name='Sandbox bank',
            enabled=True,
            mode=PaymentProvider.Mode.SANDBOX,
            supported_currencies=['USD'],
        )
        client = APIClient()
        client.force_authenticate(user)

        response = client.post(
            '/api/v1/deposits/',
            {'amount': '25.00', 'currency': 'USD', 'provider_code': provider.code},
            format='json',
            HTTP_IDEMPOTENCY_KEY='deposit-once',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(DepositRequest.objects.count(), 0)
        self.assertEqual(IdempotencyRecord.objects.count(), 0)
        self.assertEqual(PaymentAttempt.objects.count(), 0)
        self.assertEqual(Wallet.objects.filter(user=user).count(), 0)

    def test_legacy_provider_request_cannot_be_credited_and_can_only_be_rejected(self):
        user = User.objects.create_user(
            email='legacy-deposit@example.com',
            password='StrongPassphrase#2026',
            first_name='Legacy',
            last_name='Deposit',
        )
        admin = User.objects.create_superuser(
            email='legacy-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Legacy',
            last_name='Admin',
        )
        provider = PaymentProvider.objects.create(
            code='legacy-sandbox',
            display_name='Legacy provider',
            enabled=True,
            mode=PaymentProvider.Mode.SANDBOX,
            supported_currencies=['USD'],
        )
        deposit = DepositRequest.objects.create(
            user=user,
            provider=provider,
            amount='25.00',
            currency='USD',
            public_reference='legacy-provider-deposit',
        )
        admin_client = APIClient()
        admin_client.force_authenticate(admin)

        approval = admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(approval.status_code, 409)
        self.assertEqual(
            admin_client.post(
                f'/api/v1/admin/deposits/{deposit.pk}/reconcile/',
                {'sandbox_confirmed': True},
                format='json',
            ).status_code,
            404,
        )

        rejection = admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'reject', 'reason': 'No verified provider payment is available.'},
            format='json',
        )
        self.assertEqual(rejection.status_code, 200, rejection.data)
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, DepositRequest.Status.REJECTED)
        self.assertEqual(Wallet.objects.filter(user=user).count(), 0)


@override_settings(CRYPTO_DEPOSIT_WALLETS={'BTC': {'bitcoin': 'bc1qtestdepositaddress0000000000000000000'}})
class CryptoDepositWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='crypto-deposit@example.com',
            password='StrongPassphrase#2026',
            first_name='Crypto',
            last_name='Depositor',
        )
        self.admin = User.objects.create_superuser(
            email='crypto-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Crypto',
            last_name='Admin',
        )
        self.user_client = APIClient()
        self.user_client.force_authenticate(self.user)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)
        ensure_wallet(self.user, 'USD')

    def test_crypto_deposit_can_be_submitted_for_manual_review_without_crediting_wallet(self):
        payload = {
            'method': 'crypto',
            'amount': '15.25',
            'currency': 'USD',
            'asset': 'BTC',
            'network': 'bitcoin',
            'transaction_hash': 'a' * 64,
        }
        created = self.user_client.post(
            '/api/v1/deposits/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='crypto-deposit-once',
        )

        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['status'], DepositRequest.Status.PENDING)
        self.assertEqual(DepositRequest.objects.count(), 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)
        available = self.user.wallets.get(currency='USD').ledger_accounts.get(
            account_type=LedgerAccount.Type.AVAILABLE,
        )
        self.assertEqual(account_balance(available), 0)

    def test_options_return_configured_deposit_address(self):
        response = self.user_client.get('/api/v1/deposits/options/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['results'], [{
            'asset': 'BTC',
            'network': 'bitcoin',
            'address': 'bc1qtestdepositaddress0000000000000000000',
            'currency': 'USD',
        }])

    @override_settings(CRYPTO_DEPOSIT_WALLETS={
        'BTC': {'Bitcoin': 'btc-test-address-000000000000000000'},
        'ETH': {'Ethereum': 'eth-test-address-000000000000000000'},
        'GRAM': {'TON': 'gram-test-address-000000000000000000'},
        'SOL': {'Solana': 'sol-test-address-000000000000000000'},
        'USDC': {'ERC20': 'erc20-test-address-000000000000000000'},
        'USDT': {'ERC20': 'erc20-test-address-000000000000000000'},
    })
    def test_options_include_configured_addresses_for_manual_review(self):
        response = self.user_client.get('/api/v1/deposits/options/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 6)

    def test_crypto_deposit_approval_requires_manual_confirmation_and_credits_once(self):
        deposit = DepositRequest.objects.create(
            user=self.user,
            amount='15.25',
            currency='USD',
            public_reference='unverified-crypto-deposit',
            asset='BTC',
            network='bitcoin',
            wallet_address='bc1qtestdepositaddress0000000000000000000',
            transaction_hash='c' * 64,
        )

        response = self.admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'approve'},
            format='json',
        )

        self.assertEqual(response.status_code, 400, response.data)
        deposit.refresh_from_db()
        available = self.user.wallets.get(currency='USD').ledger_accounts.get(
            account_type=LedgerAccount.Type.AVAILABLE,
        )
        self.assertEqual(deposit.status, DepositRequest.Status.PENDING)
        self.assertIsNone(deposit.ledger_journal_id)
        self.assertEqual(account_balance(available), 0)

        response = self.admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'approve', 'manual_verification_confirmed': True},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, DepositRequest.Status.APPROVED)
        self.assertIsNotNone(deposit.ledger_journal_id)
        self.assertEqual(account_balance(available), Decimal('15.25'))
        self.assertTrue(AuditEvent.objects.filter(
            action='deposit.crypto_manually_verified_and_credited',
            actor=self.admin,
        ).exists())

        repeated = self.admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'approve', 'manual_verification_confirmed': True},
            format='json',
        )
        self.assertEqual(repeated.status_code, 409, repeated.data)
        self.assertEqual(account_balance(available), Decimal('15.25'))

    @skipUnlessDBFeature('has_select_for_update')
    def test_crypto_deposit_approval_locks_request_without_locking_nullable_provider_join(self):
        deposit = DepositRequest.objects.create(
            user=self.user,
            amount='15.25',
            currency='USD',
            public_reference='postgres-lock-target-deposit',
            asset='BTC',
            network='bitcoin',
            wallet_address='bc1qtestdepositaddress0000000000000000000',
            transaction_hash='e' * 64,
        )

        response = self.admin_client.post(
            f'/api/v1/admin/deposits/{deposit.pk}/review/',
            {'action': 'approve', 'manual_verification_confirmed': True},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, DepositRequest.Status.APPROVED)
        self.assertIsNotNone(deposit.ledger_journal_id)

    def test_duplicate_transaction_hash_is_rejected_without_creating_second_deposit(self):
        payload = {
            'method': 'crypto',
            'amount': '15.25',
            'currency': 'USD',
            'asset': 'BTC',
            'network': 'bitcoin',
            'transaction_hash': 'd' * 64,
        }
        first = self.user_client.post(
            '/api/v1/deposits/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='crypto-deposit-first',
        )
        duplicate = self.user_client.post(
            '/api/v1/deposits/',
            {**payload, 'amount': '20.00', 'transaction_hash': 'D' * 64},
            format='json',
            HTTP_IDEMPOTENCY_KEY='crypto-deposit-duplicate',
        )

        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(duplicate.status_code, 409, duplicate.data)
        self.assertEqual(DepositRequest.objects.count(), 1)

    @patch('apps.deposits.services.urlopen')
    def test_quote_returns_crypto_amount_and_ten_minute_expiration(self, open_url):
        cache.delete('deposit_spot_price:BTC')
        open_url.return_value = BytesIO(json.dumps({
            'data': {'base': 'BTC', 'currency': 'USD', 'amount': '70000.00'},
        }).encode())

        response = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'BTC', 'network': 'bitcoin', 'amount': '18.00'},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['amount_usd'], '18.00')
        self.assertEqual(response.data['price_usd'], '70000.00')
        self.assertEqual(response.data['crypto_amount'], '0.00025715')
        self.assertEqual(response.data['provider'], 'coinbase_spot')
        quoted_at = datetime.fromisoformat(response.data['quoted_at'])
        expires_at = datetime.fromisoformat(response.data['expires_at'])
        self.assertEqual((expires_at - quoted_at).total_seconds(), 600)
        open_url.assert_called_once()

    @override_settings(CRYPTO_DEPOSIT_WALLETS={
        'GRAM': {'TON': 'gram-test-address-000000000000000000'},
    })
    @patch('apps.deposits.services.urlopen')
    def test_gram_quote_uses_coin_gecko_asset_id_and_reports_provider(self, open_url):
        cache.delete('deposit_spot_price:coingecko:the-open-network')
        open_url.return_value = BytesIO(json.dumps({
            'the-open-network': {'usd': 0.85},
        }).encode())

        response = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'GRAM', 'network': 'TON', 'amount': '18.00'},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['price_usd'], '0.85')
        self.assertEqual(response.data['provider'], 'coingecko_simple_price')
        self.assertIn(
            'api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=usd',
            open_url.call_args.args[0].full_url,
        )

    @patch('apps.deposits.services.urlopen')
    def test_quote_reuses_a_cached_spot_price(self, open_url):
        cache.delete('deposit_spot_price:BTC')
        open_url.return_value = BytesIO(json.dumps({
            'data': {'base': 'BTC', 'currency': 'USD', 'amount': '70000.00'},
        }).encode())

        first = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'BTC', 'network': 'bitcoin', 'amount': '18.00'},
        )
        second = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'BTC', 'network': 'bitcoin', 'amount': '36.00'},
        )

        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data['crypto_amount'], '0.00051429')
        open_url.assert_called_once()

    @patch('apps.deposits.services.urlopen')
    def test_quote_rejects_malformed_price_service_response(self, open_url):
        cache.delete('deposit_spot_price:BTC')
        open_url.return_value = BytesIO(b'{"data":{"base":"ETH","currency":"USD","amount":"2000"}}')

        response = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'BTC', 'network': 'bitcoin', 'amount': '18.00'},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['error']['code'], 'configuration_unavailable')

    def test_quote_rejects_networks_without_a_configured_wallet(self):
        response = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'ETH', 'network': 'Ethereum', 'amount': '18.00'},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['error']['code'], 'invalid')
        self.assertIn('network', response.data['error']['fields'])

    @patch('apps.deposits.services.urlopen', side_effect=URLError('price service offline'))
    def test_quote_returns_an_explicit_error_when_price_service_is_unavailable(self, open_url):
        cache.delete('deposit_spot_price:BTC')

        response = self.user_client.get(
            '/api/v1/deposits/quote/',
            {'asset': 'BTC', 'network': 'bitcoin', 'amount': '18.00'},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['error']['code'], 'configuration_unavailable')
        open_url.assert_called_once()


class ProviderCheckoutFailureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='provider-checkout@example.com',
            password='StrongPassphrase#2026',
            first_name='Provider',
            last_name='Checkout',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_paypal_and_visa_fail_safely_without_financial_records(self):
        expected_message = 'Unable to process your payment at the moment. Please try again later.'

        for provider_code in ('paypal', 'visa'):
            with self.subTest(provider_code=provider_code):
                response = self.client.post(
                    '/api/v1/deposits/provider-checkout/',
                    {
                        'provider_code': provider_code,
                        'amount': '25.00',
                        'currency': 'USD',
                    },
                    format='json',
                )

                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.data['error']['message'], expected_message)

        self.assertEqual(DepositRequest.objects.count(), 0)
        self.assertEqual(PaymentAttempt.objects.count(), 0)
        self.assertEqual(Wallet.objects.filter(user=self.user).count(), 0)
        self.assertEqual(
            AuditEvent.objects.filter(
                actor=self.user,
                action='deposit.provider_checkout_failed',
                outcome=AuditEvent.Outcome.FAILURE,
            ).count(),
            2,
        )
        event = AuditEvent.objects.filter(actor=self.user).order_by('created_at').first()
        self.assertIsNotNone(event)
        self.assertEqual(
            set(event.metadata),
            {'provider_code', 'reason_code'},
        )
        self.assertEqual(event.metadata['reason_code'], 'provider_integration_unavailable')

    def test_card_details_are_rejected_and_never_logged(self):
        response = self.client.post(
            '/api/v1/deposits/provider-checkout/',
            {
                'provider_code': 'visa',
                'amount': '25.00',
                'currency': 'USD',
                'card_number': '4111111111111111',
                'cvv': '123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(AuditEvent.objects.count(), 0)
        self.assertEqual(DepositRequest.objects.count(), 0)
        self.assertEqual(PaymentAttempt.objects.count(), 0)
