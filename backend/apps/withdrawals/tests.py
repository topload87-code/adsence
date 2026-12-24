from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.db import close_old_connections, connections
from django.utils import timezone
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.common.exceptions import StateConflict
from apps.business_rules.models import RuleVersion
from apps.plans.models import Plan, PlanSubscription
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import account_balance, ensure_wallet, post_journal, system_account
from apps.withdrawals.models import WithdrawalRequest, WithdrawalSettlementEvidence
from apps.withdrawals.services import (
    _validate_plan_wait,
    _validate_withdrawal_plan_eligibility,
    quote_withdrawal,
)


class DefaultWithdrawalRulesTests(TestCase):
    def test_usd_payout_quote_uses_seeded_withdrawal_rules(self):
        quote = quote_withdrawal(method_code='paypal', amount='100.00')

        self.assertEqual(quote['minimum'], '100.00')
        self.assertEqual(quote['maximum'], '10000.00')
        self.assertEqual(quote['fee_amount'], '1.25')
        self.assertEqual(quote['net_amount'], '98.75')

    def test_custom_withdrawal_wait_uses_the_user_override(self):
        user = User(withdrawal_wait_days_override=3)
        purchase_time = timezone.now() - timedelta(days=2)

        with self.assertRaises(StateConflict):
            _validate_plan_wait(user, purchase_time)

        _validate_plan_wait(user, timezone.now() - timedelta(days=3, seconds=1))

    def test_default_withdrawal_wait_remains_twenty_days(self):
        user = User()
        purchase_time = timezone.now() - timedelta(days=19)

        with self.assertRaises(StateConflict):
            _validate_plan_wait(user, purchase_time)

        _validate_plan_wait(user, timezone.now() - timedelta(days=20, seconds=1))

    def test_withdrawal_exemption_bypasses_the_plan_and_wait_requirements(self):
        user = User(withdrawal_restriction_exempt=True)
        _validate_withdrawal_plan_eligibility(user)

        user.withdrawal_restriction_exempt = False
        with self.assertRaises(StateConflict):
            _validate_withdrawal_plan_eligibility(user)


class TonWithdrawalWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='ton-withdrawal@example.com',
            password='StrongPassphrase#2026',
            first_name='Ton',
            last_name='User',
            email_verified=True,
        )
        self.admin = User.objects.create_superuser(
            email='ton-withdrawal-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Ton',
            last_name='Admin',
        )
        self.user_client = APIClient()
        self.user_client.force_authenticate(self.user)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)
        self._rule('withdrawal.minimum', '0.000000001', 'TON')
        self._rule('withdrawal.maximum', '10', 'TON')
        self._rule('withdrawal.fee.fixed', '0', 'TON')
        self._rule('withdrawal.fee.percentage', '0', 'TON')
        self._rule('currency.decimal_places', '9', 'TON')
        self._rule('currency.rounding_mode', 'ROUND_HALF_UP', 'TON')
        self.wallet = ensure_wallet(self.user, 'TON')
        self.available = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        self.reserved = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)
        self._post_funding(self.available, '2.500000000', 'TON', 'test:user-funding')
        self.treasury_available = system_account(
            code='withdrawal:treasury:available:TON:ton',
            currency='TON',
            account_type=LedgerAccount.Type.ASSET,
        )
        self.treasury_reserved = system_account(
            code='withdrawal:treasury:reserved:TON:ton',
            currency='TON',
            account_type=LedgerAccount.Type.ASSET,
        )
        plan = Plan.objects.create(
            code=f'ton-withdrawal-{self.user.pk.hex}',
            name='TON withdrawal test plan',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        plan_asset = system_account(
            code=f'test:ton-withdrawal-plan-asset:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        plan_equity = system_account(
            code=f'test:ton-withdrawal-plan-equity:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.EQUITY,
        )
        plan_journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            lines=[
                (plan_asset, LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (plan_equity, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=22)
        LedgerJournal.objects.filter(pk=plan_journal.pk).update(posted_at=purchase_time)
        PlanSubscription.objects.create(
            user=self.user,
            plan=plan,
            plan_snapshot={'name': plan.name},
            starts_at=purchase_time,
            ends_at=purchase_time + timedelta(days=30),
            ledger_journal=plan_journal,
        )
    def _rule(self, key, value, currency):
        latest = RuleVersion.objects.filter(key=key, scope='global', currency=currency).order_by('-version').first()
        return RuleVersion.objects.create(
            key=key,
            scope='global',
            currency=currency,
            version=latest.version + 1 if latest else 1,
            value={'value': value},
            changed_by=None,
            change_reason='Explicit isolated withdrawal test policy',
        )

    def _post_funding(self, account, amount, currency, source_id):
        equity = system_account(
            code=f'test:funding-equity:{source_id}',
            currency=currency,
            account_type=LedgerAccount.Type.EQUITY,
        )
        if account.account_type == LedgerAccount.Type.AVAILABLE:
            lines = [
                (equity, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (account, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ]
        else:
            lines = [
                (account, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (equity, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ]
        post_journal(
            journal_type='test_funding',
            source_type='test_fixture',
            source_id=source_id,
            lines=lines,
        )

    def _fund_treasury(self, amount):
        self._post_funding(self.treasury_available, amount, 'TON', 'test:treasury-funding')

    def _create(self, key='ton-withdrawal-once', amount='1.250000001'):
        return self.user_client.post(
            '/api/v1/withdrawals/',
            {
                'amount': amount,
                'currency': 'TON',
                'payout_destination': f'EQ{"A" * 46}',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def _create_with_mocked_price(self, **kwargs):
        with patch('apps.withdrawals.services.crypto_spot_price_usd', return_value=Decimal('100')):
            return self._create(**kwargs)

    def test_ton_amount_is_reserved_then_released_when_admin_rejects(self):
        self._fund_treasury('2.000000000')
        created = self._create_with_mocked_price()

        self.assertEqual(created.status_code, 201, created.data)
        withdrawal = WithdrawalRequest.objects.get(pk=created.data['id'])
        self.assertEqual(withdrawal.amount, Decimal('1.250000001'))
        self.assertEqual(account_balance(self.available), Decimal('1.249999999'))
        self.assertEqual(account_balance(self.reserved), Decimal('1.250000001'))
        self.assertEqual(account_balance(self.treasury_available), Decimal('0.749999999'))
        self.assertEqual(account_balance(self.treasury_reserved), Decimal('1.250000001'))

        rejected = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal.pk}/review/',
            {'action': 'reject', 'reason': 'Destination could not be verified.'},
            format='json',
        )

        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(rejected.data['status'], WithdrawalRequest.Status.REJECTED)
        self.assertEqual(account_balance(self.available), Decimal('2.500000000'))
        self.assertEqual(account_balance(self.reserved), Decimal('0'))
        self.assertEqual(account_balance(self.treasury_available), Decimal('2.000000000'))
        self.assertEqual(account_balance(self.treasury_reserved), Decimal('0'))

    def test_ton_withdrawal_can_be_paid_once_with_external_reference(self):
        self._fund_treasury('2.000000000')
        created = self._create_with_mocked_price(key='ton-withdrawal-paid')
        self.assertEqual(created.status_code, 201, created.data)
        withdrawal_id = created.data['id']

        approved = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/review/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data['status'], WithdrawalRequest.Status.APPROVED)
        self.assertEqual(account_balance(self.reserved), Decimal('1.250000001'))

        paid = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            {
                'payout_reference': 'ton-external-transaction-001',
                'paid_amount': created.data['payout_amount'],
                'currency': created.data['payout_currency'],
                'destination_mask': 'EQ***...A',
                'executed_at': timezone.now().isoformat(),
                'external_execution_confirmed': True,
                'supporting_reference': 'operator-batch-001',
            },
            format='json',
        )
        self.assertEqual(paid.status_code, 200, paid.data)
        self.assertEqual(paid.data['status'], WithdrawalRequest.Status.PAID)
        self.assertEqual(paid.data['payout_reference'], 'ton-external-transaction-001')
        self.assertEqual(account_balance(self.reserved), Decimal('0'))
        self.assertEqual(account_balance(self.treasury_reserved), Decimal('0'))

        duplicate = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            {
                'payout_reference': 'ton-external-transaction-001',
                'paid_amount': created.data['payout_amount'],
                'currency': created.data['payout_currency'],
                'destination_mask': 'EQ***...A',
                'executed_at': timezone.now().isoformat(),
                'external_execution_confirmed': True,
                'supporting_reference': 'operator-batch-001',
            },
            format='json',
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(WithdrawalRequest.objects.get(pk=withdrawal_id).status, WithdrawalRequest.Status.PAID)

    def test_settlement_rejects_missing_or_inconsistent_evidence(self):
        self._fund_treasury('2.000000000')
        created = self._create_with_mocked_price(key='ton-withdrawal-negative-evidence')
        withdrawal_id = created.data['id']
        approved = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/review/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(approved.status_code, 200)

        missing = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            {},
            format='json',
        )
        self.assertEqual(missing.status_code, 400)

        inconsistent = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            {
                'payout_reference': 'ton-negative-evidence-001',
                'paid_amount': '0.01',
                'currency': 'TON',
                'destination_mask': 'EQ***...A',
                'executed_at': timezone.now().isoformat(),
                'external_execution_confirmed': True,
                'supporting_reference': 'operator-batch-negative',
            },
            format='json',
        )
        self.assertEqual(inconsistent.status_code, 400)
        self.assertFalse(WithdrawalSettlementEvidence.objects.filter(withdrawal_id=withdrawal_id).exists())

    def test_settlement_rejects_missing_settlement_reference_and_unauthorized_admin(self):
        self._fund_treasury('2.000000000')
        created = self._create_with_mocked_price(key='ton-withdrawal-authorization')
        withdrawal_id = created.data['id']
        approved = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/review/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(approved.status_code, 200)
        evidence = {
            'payout_reference': '',
            'paid_amount': created.data['payout_amount'],
            'currency': created.data['payout_currency'],
            'destination_mask': 'EQ***...A',
            'executed_at': timezone.now().isoformat(),
            'external_execution_confirmed': True,
            'supporting_reference': 'operator-batch-negative',
        }
        missing_reference = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            evidence,
            format='json',
        )
        self.assertEqual(missing_reference.status_code, 400)

        regular = User.objects.create_user(
            email='withdrawal-negative-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Negative',
            last_name='User',
        )
        regular_client = APIClient()
        regular_client.force_authenticate(regular)
        evidence['payout_reference'] = 'ton-unauthorized-001'
        unauthorized = regular_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/mark-paid/',
            evidence,
            format='json',
        )
        self.assertEqual(unauthorized.status_code, 403)
        self.assertEqual(WithdrawalRequest.objects.get(pk=withdrawal_id).status, WithdrawalRequest.Status.APPROVED)

    def test_withdrawal_fails_without_treasury_balance_and_does_not_reserve_user_funds(self):
        self._fund_treasury('1.000000000')

        response = self._create_with_mocked_price(key='ton-withdrawal-insufficient-treasury')

        self.assertEqual(response.status_code, 409)
        self.assertFalse(WithdrawalRequest.objects.exists())
        self.assertEqual(account_balance(self.available), Decimal('2.500000000'))
        self.assertEqual(account_balance(self.reserved), Decimal('0'))

    def test_legacy_ton_withdrawal_enforces_the_usd_minimum(self):
        response = self._create_with_mocked_price(
            key='ton-withdrawal-usd-minimum',
            amount='0.500000000',
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(
            response.data['error']['fields']['amount'][0],
            'The minimum withdrawal is 1.000000000 TON.',
        )
        self.assertEqual(account_balance(self.available), Decimal('2.500000000'))
        self.assertEqual(account_balance(self.reserved), Decimal('0'))

    def test_unverified_user_cannot_create_withdrawal_or_reserve_balance(self):
        self.user.email_verified = False
        self.user.save(update_fields=['email_verified'])

        response = self._create_with_mocked_price(key='unverified-ton-withdrawal')

        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            response.data['error']['message'],
            'Verify your email address before requesting a withdrawal.',
        )
        self.assertFalse(WithdrawalRequest.objects.exists())
        self.assertEqual(account_balance(self.available), Decimal('2.500000000'))
        self.assertEqual(account_balance(self.reserved), Decimal('0'))


class ConfiguredPayoutMethodTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='payout-method-user@example.com',
            password='StrongPassphrase#2026',
            first_name='Payout',
            last_name='User',
            email_verified=True,
        )
        self.admin = User.objects.create_superuser(
            email='payout-method-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Payout',
            last_name='Admin',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(self.admin)
        for key, value in [
            ('withdrawal.minimum', '100.00'),
            ('withdrawal.maximum', '10000.00'),
            ('withdrawal.fee.fixed', '0.25'),
            ('withdrawal.fee.percentage', '1'),
            ('currency.decimal_places', '2'),
            ('currency.rounding_mode', 'ROUND_HALF_UP'),
        ]:
            RuleVersion.objects.create(
                key=key,
                scope='global',
                currency='USD',
                version=(RuleVersion.objects.filter(
                    key=key,
                    scope='global',
                    currency='USD',
                ).order_by('-version').values_list('version', flat=True).first() or 0) + 1,
                value={'value': value},
                changed_by=None,
                change_reason='Configured withdrawal method test',
            )
        self.wallet = ensure_wallet(self.user, 'USD')
        self.available = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        self.reserved = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)
        self._fund(self.available, '500.00', 'available')
        self.treasury_available = system_account(
            code='withdrawal:treasury:available:USD:bank_transfer',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        self.treasury_reserved = system_account(
            code='withdrawal:treasury:reserved:USD:bank_transfer',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        self._fund(self.treasury_available, '500.00', 'treasury')
        plan = Plan.objects.get(code='google-pro', version=1)
        plan_asset = system_account(
            code=f'test:payout-plan-asset:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        plan_equity = system_account(
            code=f'test:payout-plan-equity:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.EQUITY,
        )
        journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            lines=[
                (plan_asset, LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (plan_equity, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=22)
        LedgerJournal.objects.filter(pk=journal.pk).update(posted_at=purchase_time)
        subscription = PlanSubscription.objects.create(
            user=self.user,
            plan=plan,
            plan_snapshot={'name': plan.name},
            starts_at=purchase_time,
            ends_at=purchase_time + timedelta(days=30),
            ledger_journal=journal,
        )

    def _fund(self, account, amount, suffix):
        equity = system_account(
            code=f'test:payout-funding:{suffix}:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.EQUITY,
        )
        if account.account_type == LedgerAccount.Type.AVAILABLE:
            lines = [
                (equity, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (account, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ]
        else:
            lines = [
                (account, LedgerEntry.Side.DEBIT, Decimal(amount)),
                (equity, LedgerEntry.Side.CREDIT, Decimal(amount)),
            ]
        post_journal(
            journal_type='test_funding',
            source_type='test_fixture',
            source_id=f'{suffix}:{self.user.pk}',
            lines=lines,
        )

    def test_options_include_requested_payout_methods_and_network_variants(self):
        response = self.client.get('/api/v1/withdrawals/options/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [method['code'] for method in response.data['methods']],
            [
                'paypal',
                'visa',
                'btc',
                'usdt-trc20',
                'usdt-erc20',
                'usdc-erc20',
                'usdc-polygon',
                'gram-ton',
            ],
        )

    def test_visa_withdrawal_rejects_raw_card_numbers(self):
        response = self.client.post(
            '/api/v1/withdrawals/',
            {
                'method': 'visa',
                'amount': '100.00',
                'payout_destination': '4111 1111 1111 1111',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='payout-method-visa-card-test',
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('payout_destination', response.data['error']['fields'])
        self.assertFalse(WithdrawalRequest.objects.exists())

    def test_payout_address_must_match_selected_network(self):
        response = self.client.post(
            '/api/v1/withdrawals/',
            {
                'method': 'usdt-erc20',
                'amount': '100.00',
                'payout_destination': 'T' + 'a' * 33,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='payout-method-wrong-network-test',
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('payout_destination', response.data['error']['fields'])
        self.assertFalse(WithdrawalRequest.objects.exists())

    def _new_user(self, email, amount):
        user = User.objects.create_user(
            email=email,
            password='StrongPassphrase#2026',
            first_name='Eligibility',
            last_name='User',
            email_verified=True,
        )
        wallet = ensure_wallet(user, 'USD')
        available = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        if Decimal(amount) > 0:
            self._fund(available, amount, f'eligibility:{email}')
        client = APIClient()
        client.force_authenticate(user)
        return user, client, available

    def _add_plan_purchase(self, user, *, days_ago):
        plan = Plan.objects.create(
            code=f'eligibility-{user.pk.hex}',
            name='Eligibility test plan',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        wallet = user.wallets.get(currency='USD')
        available = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        revenue = system_account(
            code=f'test:eligibility-plan-revenue:{user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.REVENUE,
        )
        journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            actor=user,
            lines=[
                (available, LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (revenue, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=days_ago)
        LedgerJournal.objects.filter(pk=journal.pk).update(posted_at=purchase_time)
        return PlanSubscription.objects.create(
            user=user,
            plan=plan,
            plan_snapshot={'name': plan.name},
            starts_at=purchase_time,
            ends_at=purchase_time + timedelta(days=30),
            ledger_journal=journal,
        )

    def _request_paypal(self, client, amount, key):
        return client.post(
            '/api/v1/withdrawals/',
            {
                'method': 'paypal',
                'amount': amount,
                'payout_destination': 'eligibility@example.com',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_email_verification_is_first_and_next_attempt_continues(self):
        self.user.email_verified = False
        self.user.save(update_fields=['email_verified'])

        unverified = self._request_paypal(self.client, '100.00', 'email-required-first')

        self.assertEqual(unverified.status_code, 403, unverified.data)
        self.assertEqual(
            unverified.data['error']['message'],
            'Verify your email address before requesting a withdrawal.',
        )
        self.assertFalse(WithdrawalRequest.objects.exists())
        self.assertEqual(account_balance(self.available), Decimal('500.00'))

        self.user.email_verified = True
        self.user.save(update_fields=['email_verified'])
        eligible = self._request_paypal(self.client, '100.00', 'email-verified-retry')

        self.assertEqual(eligible.status_code, 201, eligible.data)

    def test_zero_balance_is_reported_before_missing_plan(self):
        _, client, _ = self._new_user('eligibility-empty@example.com', '0')

        response = self._request_paypal(client, '100.00', 'eligibility-empty-balance')

        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['error']['message'], 'Your available balance is empty. Add funds before requesting a withdrawal.')
        self.assertFalse(WithdrawalRequest.objects.exists())

    def test_available_balance_is_reported_before_missing_plan_and_minimum(self):
        user, client, available = self._new_user('eligibility-no-plan@example.com', '50.00')
        quote = client.get('/api/v1/withdrawals/quote/?method=paypal&amount=50.00')

        self.assertEqual(quote.status_code, 200, quote.data)
        response = self._request_paypal(client, '50.00', 'eligibility-no-plan')

        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['error']['message'], 'Buy at least one plan before requesting a withdrawal.')
        self.assertEqual(account_balance(available), Decimal('50.00'))
        self.assertFalse(WithdrawalRequest.objects.filter(user=user).exists())

    def test_twenty_day_wait_is_checked_before_minimum(self):
        user, client, available = self._new_user('eligibility-recent-plan@example.com', '101.00')
        self._add_plan_purchase(user, days_ago=19)

        response = self._request_paypal(client, '50.00', 'eligibility-recent-plan')

        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(
            response.data['error']['message'],
            'Withdrawals become available 20 full days after your first successful plan purchase.',
        )
        self.assertEqual(account_balance(available), Decimal('100.00'))
        self.assertFalse(WithdrawalRequest.objects.filter(user=user).exists())

    def test_minimum_is_checked_after_balance_plan_and_full_wait(self):
        user, client, available = self._new_user('eligibility-below-minimum@example.com', '51.00')
        self._add_plan_purchase(user, days_ago=21)

        response = self._request_paypal(client, '50.00', 'eligibility-below-minimum')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(
            response.data['error']['fields']['amount'][0],
            'The minimum withdrawal is 100.00 USD.',
        )
        self.assertEqual(account_balance(available), Decimal('50.00'))
        self.assertFalse(WithdrawalRequest.objects.filter(user=user).exists())

    def test_amount_above_balance_is_rejected_before_missing_plan(self):
        user, client, available = self._new_user('eligibility-over-balance@example.com', '50.00')

        response = self._request_paypal(client, '100.00', 'eligibility-over-balance')

        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(
            response.data['error']['message'],
            'Your available balance is lower than the amount requested. Reduce the amount or add funds.',
        )
        self.assertEqual(account_balance(available), Decimal('50.00'))
        self.assertFalse(WithdrawalRequest.objects.filter(user=user).exists())

    def test_exactly_twenty_days_since_ledger_purchase_is_eligible(self):
        user, client, _ = self._new_user('eligibility-exactly-twenty-days@example.com', '101.00')
        self._add_plan_purchase(user, days_ago=20)

        response = self._request_paypal(client, '100.00', 'eligibility-exactly-twenty-days')

        self.assertEqual(response.status_code, 201, response.data)

    @patch('apps.withdrawals.services.crypto_spot_price_usd', return_value=Decimal('50000'))
    def test_btc_quote_uses_live_spot_price_and_configured_usd_fee(self, get_price):
        response = self.client.get('/api/v1/withdrawals/quote/?method=btc&amount=100.00')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['fee_amount'], '1.25')
        self.assertEqual(response.data['net_amount'], '98.75')
        self.assertEqual(response.data['payout_amount'], '0.00197500')
        self.assertEqual(response.data['units_per_usd'], '0.00002000')
        get_price.assert_called_once_with('BTC')

    @patch('apps.withdrawals.services.crypto_spot_price_usd', return_value=Decimal('1'))
    def test_crypto_withdrawal_reserves_usd_and_keeps_manual_payout_details(self, get_price):
        response = self.client.post(
            '/api/v1/withdrawals/',
            {
                'method': 'usdt-trc20',
                'amount': '100.00',
                'payout_destination': 'T' + 'a' * 33,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='payout-method-usdt-test',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['currency'], 'USD')
        self.assertEqual(response.data['network'], 'usdt-trc20')
        self.assertEqual(response.data['payout_currency'], 'USDT')
        self.assertEqual(response.data['payout_amount'], '98.750000')
        withdrawal = WithdrawalRequest.objects.get(pk=response.data['id'])
        self.assertEqual(withdrawal.payout_currency, 'USDT')
        self.assertEqual(withdrawal.payout_amount, Decimal('98.750000'))
        self.assertEqual(account_balance(self.available), Decimal('400.00'))
        self.assertEqual(account_balance(self.reserved), Decimal('100.00'))
        self.assertEqual(account_balance(self.treasury_available), Decimal('401.25'))
        self.assertEqual(account_balance(self.treasury_reserved), Decimal('98.75'))
        get_price.assert_called_once_with('USDT')

        rejected = self.admin_client.post(
            f'/api/v1/admin/withdrawals/{withdrawal.pk}/review/',
            {'action': 'reject', 'reason': 'Destination could not be verified.'},
            format='json',
        )

        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(account_balance(self.available), Decimal('500.00'))
        self.assertEqual(account_balance(self.reserved), Decimal('0'))
        self.assertEqual(account_balance(self.treasury_available), Decimal('500.00'))
        self.assertEqual(account_balance(self.treasury_reserved), Decimal('0'))


class ConcurrentWithdrawalTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='concurrent-withdrawal@example.com',
            password='StrongPassphrase#2026',
            first_name='Concurrent',
            last_name='User',
            email_verified=True,
        )
        for key, value in [
            ('withdrawal.minimum', '100.00'),
            ('withdrawal.maximum', '10000.00'),
            ('withdrawal.fee.fixed', '0.00'),
            ('withdrawal.fee.percentage', '0'),
            ('currency.decimal_places', '2'),
            ('currency.rounding_mode', 'ROUND_HALF_UP'),
        ]:
            version = RuleVersion.objects.filter(
                key=key,
                scope='global',
                currency='USD',
            ).order_by('-version').values_list('version', flat=True).first() or 0
            RuleVersion.objects.create(
                key=key,
                scope='global',
                currency='USD',
                version=version + 1,
                value={'value': value},
                changed_by=None,
                change_reason='Concurrent withdrawal test',
            )
        wallet = ensure_wallet(self.user, 'USD')
        available = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        reserved = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)
        equity = system_account(
            code=f'test:concurrent-withdrawal-equity:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.EQUITY,
        )
        post_journal(
            journal_type='test_funding',
            source_type='test_fixture',
            source_id=f'concurrent:{self.user.pk}',
            lines=[
                (equity, LedgerEntry.Side.DEBIT, Decimal('101.00')),
                (available, LedgerEntry.Side.CREDIT, Decimal('101.00')),
            ],
        )
        plan = Plan.objects.create(
            code=f'concurrent-withdrawal-{self.user.pk.hex}',
            name='Concurrent withdrawal test plan',
            price=Decimal('1.00'),
            currency='USD',
            version=1,
            status=Plan.Status.PUBLISHED,
        )
        revenue = system_account(
            code=f'test:concurrent-withdrawal-plan-revenue:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.REVENUE,
        )
        journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            actor=self.user,
            lines=[
                (available, LedgerEntry.Side.DEBIT, Decimal('1.00')),
                (revenue, LedgerEntry.Side.CREDIT, Decimal('1.00')),
            ],
        )
        purchase_time = timezone.now() - timedelta(days=21)
        LedgerJournal.objects.filter(pk=journal.pk).update(posted_at=purchase_time)
        PlanSubscription.objects.create(
            user=self.user,
            plan=plan,
            plan_snapshot={'name': plan.name},
            starts_at=purchase_time,
            ends_at=purchase_time + timedelta(days=30),
            ledger_journal=journal,
        )
        treasury_available = system_account(
            code='withdrawal:treasury:available:USD:bank_transfer',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        treasury_reserved = system_account(
            code='withdrawal:treasury:reserved:USD:bank_transfer',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        treasury_equity = system_account(
            code=f'test:concurrent-withdrawal-treasury-equity:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.EQUITY,
        )
        post_journal(
            journal_type='test_funding',
            source_type='test_fixture',
            source_id=f'concurrent-treasury:{self.user.pk}',
            lines=[
                (treasury_available, LedgerEntry.Side.DEBIT, Decimal('200.00')),
                (treasury_equity, LedgerEntry.Side.CREDIT, Decimal('200.00')),
            ],
        )
        self.available = available
        self.reserved = reserved
        self.start_barrier = Barrier(2)

    def _submit_concurrent_request(self, key):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(User.objects.get(pk=self.user.pk))
            self.start_barrier.wait(timeout=10)
            response = client.post(
                '/api/v1/withdrawals/',
                {
                    'method': 'paypal',
                    'amount': '100.00',
                    'payout_destination': 'concurrent@example.com',
                },
                format='json',
                HTTP_IDEMPOTENCY_KEY=key,
            )
            return response.status_code, response.data
        finally:
            connections.close_all()

    def test_concurrent_requests_cannot_reserve_the_same_balance_twice(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                self._submit_concurrent_request,
                ['concurrent-withdrawal-a', 'concurrent-withdrawal-b'],
            ))

        self.assertCountEqual([status for status, _ in results], [201, 409])
        self.assertEqual(WithdrawalRequest.objects.filter(user=self.user).count(), 1)
        self.assertEqual(account_balance(self.available), Decimal('0.00'))
        self.assertEqual(account_balance(self.reserved), Decimal('100.00'))

