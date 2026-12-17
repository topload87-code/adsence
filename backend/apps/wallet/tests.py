from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.common.exceptions import IdempotencyConflict
from apps.ptc.models import Advertisement
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import (
    account_balance,
    claim_idempotency,
    complete_idempotency,
    ensure_wallet,
    externally_funded_balance,
    post_journal,
    reverse_journal,
)
from apps.withdrawals.models import WithdrawalRequest


class WalletLedgerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='ledger@example.com',
            password='StrongPassphrase#2026',
            first_name='Ledger',
            last_name='User',
        )
        self.wallet = ensure_wallet(self.user, 'USD')
        self.available = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        self.clearing = LedgerAccount.objects.create(
            code='test:deposit:clearing:USD',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )

    def test_journal_posts_balanced_entries_and_reversal_restores_balance(self):
        journal = post_journal(
            journal_type='test_funding',
            source_type='test',
            source_id='test-1',
            lines=[
                (self.clearing, LedgerEntry.Side.DEBIT, Decimal('25.00')),
                (self.available, LedgerEntry.Side.CREDIT, Decimal('25.00')),
            ],
        )
        self.assertEqual(journal.state, LedgerJournal.State.POSTED)
        self.assertEqual(account_balance(self.available), Decimal('25.00'))

        entry = journal.entries.get(account=self.available)
        entry.amount = Decimal('1.00')
        with self.assertRaises(DjangoValidationError):
            entry.save()

        reversal = reverse_journal(journal=journal)
        self.assertEqual(reversal.state, LedgerJournal.State.POSTED)
        self.assertEqual(account_balance(self.available), Decimal('0.00'))

    def test_campaign_refunds_restore_the_original_deposited_balance(self):
        reserved = self.wallet.ledger_accounts.get(account_type=LedgerAccount.Type.RESERVED)
        reward_account = LedgerAccount.objects.create(
            code=f'test:reward:clearing:{self.user.pk}',
            currency='USD',
            account_type=LedgerAccount.Type.ASSET,
        )
        post_journal(
            journal_type='crypto_deposit_manual_credit',
            source_type='deposit_request',
            source_id='deposit-1',
            lines=[
                (self.clearing, LedgerEntry.Side.DEBIT, Decimal('20.00')),
                (self.available, LedgerEntry.Side.CREDIT, Decimal('20.00')),
            ],
        )
        post_journal(
            journal_type='ptc_click_reward',
            source_type='test',
            source_id='reward-1',
            lines=[
                (reward_account, LedgerEntry.Side.DEBIT, Decimal('70.00')),
                (self.available, LedgerEntry.Side.CREDIT, Decimal('70.00')),
            ],
        )
        advertisement = Advertisement.objects.create(
            owner=self.user,
            title='Funded test campaign',
            destination_url='https://example.com/',
            duration_seconds=30,
            budget=Decimal('90.00'),
            currency='USD',
        )
        reservation = post_journal(
            journal_type='ptc_ad_budget_reservation',
            source_type='ptc_advertisement',
            source_id=advertisement.pk,
            lines=[
                (self.available, LedgerEntry.Side.DEBIT, Decimal('90.00')),
                (reserved, LedgerEntry.Side.CREDIT, Decimal('90.00')),
            ],
        )
        advertisement.funding_journal = reservation
        advertisement.save(update_fields=['funding_journal'])
        post_journal(
            journal_type='ptc_ad_budget_release',
            source_type='ptc_advertisement',
            source_id=advertisement.pk,
            lines=[
                (reserved, LedgerEntry.Side.DEBIT, Decimal('80.00')),
                (self.available, LedgerEntry.Side.CREDIT, Decimal('80.00')),
            ],
        )

        self.assertEqual(externally_funded_balance(self.wallet, available_account=self.available), Decimal('10.00'))

    def test_unbalanced_journal_is_rejected(self):
        with self.assertRaises(ValidationError):
            post_journal(
                journal_type='invalid',
                source_type='test',
                source_id='test-2',
                lines=[
                    (self.clearing, LedgerEntry.Side.DEBIT, Decimal('4.00')),
                    (self.available, LedgerEntry.Side.CREDIT, Decimal('3.00')),
                ],
            )

    def test_idempotency_replays_only_same_completed_request(self):
        record, replayed = claim_idempotency(
            scope=f'test:{self.user.pk}',
            key='attempt-1',
            request_hash='hash-a',
            actor=self.user,
        )
        self.assertFalse(replayed)
        complete_idempotency(record, status_code=201, body={'id': 'resource-1'})

        replay, replayed = claim_idempotency(
            scope=f'test:{self.user.pk}',
            key='attempt-1',
            request_hash='hash-a',
            actor=self.user,
        )
        self.assertTrue(replayed)
        self.assertEqual(replay.result_body, {'id': 'resource-1'})
        with self.assertRaises(IdempotencyConflict):
            claim_idempotency(
                scope=f'test:{self.user.pk}',
                key='attempt-1',
                request_hash='different-hash',
                actor=self.user,
            )

    def test_wallet_ledger_is_not_accessible_to_another_user(self):
        other = User.objects.create_user(
            email='other-ledger@example.com',
            password='StrongPassphrase#2026',
            first_name='Other',
            last_name='User',
        )
        other_wallet = ensure_wallet(other, 'USD')
        client = APIClient()
        client.force_authenticate(self.user)

        response = client.get(f'/api/v1/wallets/{other_wallet.pk}/ledger/')

        self.assertEqual(response.status_code, 404)


class AdminWalletTransactionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email='wallet-admin@example.com',
            password='StrongPassphrase#2026',
            first_name='Wallet',
            last_name='Admin',
        )
        self.member = User.objects.create_user(
            email='wallet-member@example.com',
            password='StrongPassphrase#2026',
            first_name='Wallet',
            last_name='Member',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.url = '/api/v1/admin/wallet-transactions/'

    def create_transaction(self, operation, amount, key, reason='Support adjustment'):
        return self.client.post(
            self.url,
            {
                'user_id': str(self.member.pk),
                'operation': operation,
                'amount': amount,
                'currency': 'USD',
                'reason': reason,
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_admin_can_post_deposit_credit_adjustment_and_withdrawal(self):
        deposit = self.create_transaction('deposit', '25.00', 'deposit-1')
        self.assertEqual(deposit.status_code, 201)
        self.assertEqual(Decimal(deposit.data['available_balance']), Decimal('25.00'))

        adjustment = self.create_transaction('balance_credit', '5.00', 'adjustment-1')
        self.assertEqual(adjustment.status_code, 201)
        self.assertEqual(Decimal(adjustment.data['available_balance']), Decimal('30.00'))

        withdrawal = self.create_transaction('withdrawal', '8.00', 'withdrawal-1')
        self.assertEqual(withdrawal.status_code, 201)
        self.assertEqual(Decimal(withdrawal.data['available_balance']), Decimal('22.00'))
        self.assertEqual(
            list(
                LedgerJournal.objects.filter(source_type='admin_wallet_operation')
                .order_by('created_at')
                .values_list('journal_type', flat=True)
            ),
            ['admin_deposit', 'admin_balance_adjustment'],
        )
        withdrawal = WithdrawalRequest.objects.get(user=self.member)
        self.assertEqual(withdrawal.status, WithdrawalRequest.Status.PENDING)
        self.assertIsNone(withdrawal.paid_at)
        self.assertEqual(
            withdrawal.reservation_journal.journal_type,
            'admin_withdrawal_reservation',
        )
        self.assertEqual(
            AuditEvent.objects.filter(action__startswith='admin.wallet.').count(),
            3,
        )
        wallets = self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/')
        self.assertEqual(wallets.status_code, 200)
        self.assertEqual(Decimal(wallets.data[0]['available']), Decimal('22.00'))

    def test_withdrawal_cannot_exceed_available_balance(self):
        response = self.create_transaction('withdrawal', '1.00', 'withdrawal-empty')

        self.assertEqual(response.status_code, 409)
        self.assertFalse(LedgerJournal.objects.filter(source_type='admin_wallet_operation').exists())

    def test_repeated_idempotency_key_does_not_duplicate_credit(self):
        first = self.create_transaction('deposit', '25.00', 'deposit-replay')
        replay = self.create_transaction('deposit', '25.00', 'deposit-replay')

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(first.data, replay.data)
        self.assertEqual(LedgerJournal.objects.filter(source_type='admin_wallet_operation').count(), 1)

    def test_manual_balance_adjustment_can_add_and_deduct_with_audit_details(self):
        deposit = self.create_transaction('deposit', '30.00', 'adjustment-fund')
        self.assertEqual(deposit.status_code, 201)
        deposit_journal = LedgerJournal.objects.get(journal_type='admin_deposit')
        self.assertFalse(deposit_journal.metadata['external_payment'])
        self.assertEqual(
            set(deposit_journal.entries.values_list('account__account_type', flat=True)),
            {LedgerAccount.Type.ASSET, LedgerAccount.Type.AVAILABLE},
        )
        addition = self.create_transaction('balance_credit', '5.00', 'adjustment-add')
        deduction = self.create_transaction('balance_debit', '8.00', 'adjustment-deduct', reason='Correcting duplicate credit')

        self.assertEqual(addition.status_code, 201, addition.data)
        self.assertEqual(deduction.status_code, 201, deduction.data)
        self.assertEqual(Decimal(deduction.data['available_balance']), Decimal('27.00'))
        adjustment = LedgerJournal.objects.get(
            journal_type='admin_balance_adjustment',
            metadata__description='Correcting duplicate credit',
        )
        self.assertEqual(adjustment.actor, self.admin)
        self.assertEqual(adjustment.metadata['admin_operation'], 'balance_debit')
        self.assertEqual(
            sum((entry.amount for entry in adjustment.entries.all()), Decimal('0')),
            Decimal('16.00'),
        )
        event = AuditEvent.objects.get(action='admin.wallet.balance_debit')
        self.assertEqual(event.actor, self.admin)
        self.assertEqual(event.metadata['user_id'], str(self.member.pk))
        self.assertEqual(event.metadata['reason'], 'Correcting duplicate credit')
        self.assertEqual(Decimal(event.metadata['available_balance_before']), Decimal('35.00'))
        self.assertEqual(Decimal(event.metadata['available_balance_after']), Decimal('27.00'))

    def test_deduction_cannot_exceed_available_balance(self):
        self.create_transaction('deposit', '3.00', 'deduction-fund')

        response = self.create_transaction('balance_debit', '4.00', 'deduction-too-large')

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            Decimal(self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/').data[0]['available']),
            Decimal('3.00'),
        )
        self.assertFalse(LedgerJournal.objects.filter(metadata__admin_operation='balance_debit').exists())

    def test_admin_withdrawal_reserves_funds_and_remains_pending_until_paid(self):
        self.create_transaction('deposit', '20.00', 'withdrawal-fund')

        response = self.create_transaction('withdrawal', '7.00', 'pending-withdrawal')

        self.assertEqual(response.status_code, 201, response.data)
        withdrawal = WithdrawalRequest.objects.get(pk=response.data['withdrawal_id'])
        self.assertEqual(withdrawal.status, WithdrawalRequest.Status.PENDING)
        self.assertIsNone(withdrawal.paid_at)
        wallet = self.member.wallets.get(currency='USD')
        balances = self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/').data[0]
        self.assertEqual(Decimal(balances['available']), Decimal('13.00'))
        self.assertEqual(Decimal(balances['reserved']), Decimal('7.00'))
        self.assertEqual(withdrawal.reservation_journal.state, LedgerJournal.State.POSTED)
        member_client = APIClient()
        member_client.force_authenticate(self.member)
        transaction_history = member_client.get('/api/v1/transactions/')
        self.assertTrue(any(
            item['type'] == 'admin_withdrawal_reservation'
            and item['withdrawal_status'] == WithdrawalRequest.Status.PENDING
            for item in transaction_history.data['results']
        ))
        self.assertEqual(
            member_client.get('/api/v1/withdrawals/').data['results'][0]['status'],
            WithdrawalRequest.Status.PENDING,
        )

        approved = self.client.post(
            f'/api/v1/admin/withdrawals/{withdrawal.pk}/review/',
            {'action': 'approve'},
            format='json',
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        paid = self.client.post(
            f'/api/v1/admin/withdrawals/{withdrawal.pk}/mark-paid/',
            {
                'payout_reference': 'manual-payout-reference-1',
                'paid_amount': str(withdrawal.payout_amount),
                'currency': withdrawal.payout_currency,
                'destination_mask': 'manual***destination',
                'executed_at': timezone.now().isoformat(),
                'external_execution_confirmed': True,
                'supporting_reference': 'operator-batch-001',
            },
            format='json',
        )
        self.assertEqual(paid.status_code, 200, paid.data)
        self.assertEqual(paid.data['status'], WithdrawalRequest.Status.PAID)
        self.assertEqual(paid.data['payout_reference'], 'manual-payout-reference-1')
        balances = self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/').data[0]
        self.assertEqual(Decimal(balances['available']), Decimal('13.00'))
        self.assertEqual(Decimal(balances['reserved']), Decimal('0.00'))
        self.assertEqual(account_balance(wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)), Decimal('13.00'))

    def test_repeated_manual_withdrawal_key_does_not_create_another_request(self):
        self.create_transaction('deposit', '20.00', 'withdrawal-idempotency-fund')
        first = self.create_transaction('withdrawal', '4.00', 'withdrawal-idempotency-once')
        replay = self.create_transaction('withdrawal', '4.00', 'withdrawal-idempotency-once')

        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(first.data, replay.data)
        self.assertEqual(WithdrawalRequest.objects.filter(user=self.member).count(), 1)
        balances = self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/').data[0]
        self.assertEqual(Decimal(balances['reserved']), Decimal('4.00'))

    def test_rejecting_manual_withdrawal_releases_reserved_funds(self):
        self.create_transaction('deposit', '15.00', 'withdrawal-reject-fund')
        created = self.create_transaction('withdrawal', '6.00', 'withdrawal-reject')
        withdrawal_id = created.data['withdrawal_id']

        rejected = self.client.post(
            f'/api/v1/admin/withdrawals/{withdrawal_id}/review/',
            {'action': 'reject', 'reason': 'Destination was not confirmed.'},
            format='json',
        )

        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(rejected.data['status'], WithdrawalRequest.Status.REJECTED)
        balances = self.client.get(f'/api/v1/admin/users/{self.member.pk}/wallets/').data[0]
        self.assertEqual(Decimal(balances['available']), Decimal('15.00'))
        self.assertEqual(Decimal(balances['reserved']), Decimal('0'))

    def test_manual_withdrawals_support_btc_and_nine_decimal_ton(self):
        cases = [
            ('BTC', '0.00000001', f'bc1q{"a" * 30}'),
            ('TON', '0.000000001', f'EQ{"A" * 46}'),
        ]
        for currency, amount, destination in cases:
            funding = self.client.post(
                self.url,
                {
                    'user_id': str(self.member.pk),
                    'operation': 'balance_credit',
                    'amount': amount,
                    'currency': currency,
                    'reason': 'Currency-specific test funding',
                },
                format='json',
                HTTP_IDEMPOTENCY_KEY=f'fund-{currency.lower()}',
            )
            self.assertEqual(funding.status_code, 201, funding.data)
            withdrawal = self.client.post(
                self.url,
                {
                    'user_id': str(self.member.pk),
                    'operation': 'withdrawal',
                    'amount': amount,
                    'currency': currency,
                    'payout_destination': destination,
                },
                format='json',
                HTTP_IDEMPOTENCY_KEY=f'withdraw-{currency.lower()}',
            )
            self.assertEqual(withdrawal.status_code, 201, withdrawal.data)
            self.assertEqual(
                WithdrawalRequest.objects.get(pk=withdrawal.data['withdrawal_id']).status,
                WithdrawalRequest.Status.PENDING,
            )

    def test_already_paid_manual_withdrawal_requires_reference_and_is_recorded_paid(self):
        self.create_transaction('deposit', '12.00', 'paid-withdrawal-fund')
        missing_reference = self.client.post(
            self.url,
            {
                'user_id': str(self.member.pk),
                'operation': 'withdrawal',
                'amount': '5.00',
                'currency': 'USD',
                'payout_status': 'paid',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='paid-withdrawal-no-reference',
        )
        self.assertEqual(missing_reference.status_code, 400)

        response = self.client.post(
            self.url,
            {
                'user_id': str(self.member.pk),
                'operation': 'withdrawal',
                'amount': '5.00',
                'currency': 'USD',
                'reference': 'external-payment-2',
                'payout_status': 'paid',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='paid-withdrawal-confirmed',
        )
        self.assertEqual(response.status_code, 201, response.data)
        withdrawal = WithdrawalRequest.objects.get(pk=response.data['withdrawal_id'])
        self.assertEqual(withdrawal.status, WithdrawalRequest.Status.PAID)
        self.assertIsNotNone(withdrawal.paid_at)
        self.assertEqual(withdrawal.payout_reference, 'external-payment-2')
        self.assertEqual(Decimal(response.data['available_balance']), Decimal('7.00'))
        self.assertEqual(Decimal(response.data['reserved_balance']), Decimal('0'))
        self.assertEqual(response.data['journal_id'], response.data['settlement_journal_id'])
        replay = self.client.post(
            self.url,
            {
                'user_id': str(self.member.pk),
                'operation': 'withdrawal',
                'amount': '5.00',
                'currency': 'USD',
                'reference': 'external-payment-2',
                'payout_status': 'paid',
            },
            format='json',
            HTTP_IDEMPOTENCY_KEY='paid-withdrawal-confirmed',
        )
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(replay.data, response.data)
        self.assertEqual(WithdrawalRequest.objects.filter(user=self.member).count(), 1)

    def test_financial_search_and_history_require_financial_permission(self):
        search = self.client.get('/api/v1/admin/financial/users/', {'q': str(self.member.pk)})
        self.assertEqual(search.status_code, 200, search.data)
        self.assertEqual(search.data['results'][0]['id'], str(self.member.pk))
        self.create_transaction('deposit', '9.00', 'history-deposit', reason='Support credit')

        history = self.client.get(f'/api/v1/admin/financial/users/{self.member.pk}/transactions/')
        self.assertEqual(history.status_code, 200, history.data)
        self.assertEqual(history.data[0]['type'], 'admin_deposit')
        self.assertEqual(history.data[0]['description'], 'Support credit')

        self.client.force_authenticate(self.member)
        denied_search = self.client.get('/api/v1/admin/financial/users/', {'q': self.member.email})
        denied_post = self.create_transaction('deposit', '1.00', 'member-denied')
        self.assertEqual(denied_search.status_code, 403)
        self.assertEqual(denied_post.status_code, 403)

    def test_manual_transactions_are_visible_to_user_transaction_history(self):
        self.create_transaction('deposit', '10.00', 'visible-deposit', reason='Support top-up')
        self.client.force_authenticate(self.member)

        response = self.client.get('/api/v1/transactions/')

        self.assertEqual(response.status_code, 200, response.data)
        manual_entry = next(item for item in response.data['results'] if item['type'] == 'admin_deposit')
        self.assertTrue(manual_entry['admin_manual'])
        self.assertEqual(manual_entry['description'], 'Support top-up')

    def test_staff_without_ledger_permission_cannot_post_wallet_transactions(self):
        staff_user = User.objects.create_user(
            email='wallet-limited-staff@example.com',
            password='StrongPassphrase#2026',
            first_name='Limited',
            last_name='Staff',
            is_staff=True,
        )
        self.client.force_authenticate(staff_user)

        response = self.create_transaction('deposit', '10.00', 'unauthorized-deposit')
        search = self.client.get('/api/v1/admin/financial/users/', {'q': self.member.email})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(search.status_code, 403)
        self.assertFalse(LedgerJournal.objects.filter(source_type='admin_wallet_operation').exists())
