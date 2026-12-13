from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.business_rules.models import RuleVersion
from apps.commissions.models import Commission
from apps.commissions.services import approve_commission, calculate_commission, pay_commission
from apps.wallet.services import account_balance
from apps.wallet.models import LedgerAccount


class CommissionServiceTests(TestCase):
    def setUp(self):
        self.beneficiary = User.objects.create_user(
            email='commission-beneficiary@example.com',
            password='StrongPassphrase#2026',
            first_name='Commission',
            last_name='Beneficiary',
        )
        self.source_user = User.objects.create_user(
            email='commission-source@example.com',
            password='StrongPassphrase#2026',
            first_name='Commission',
            last_name='Source',
        )
        self.reviewer = User.objects.create_user(
            email='commission-reviewer@example.com',
            password='StrongPassphrase#2026',
            first_name='Commission',
            last_name='Reviewer',
            is_staff=True,
        )
        self._rule('commission.referral.percentage', '10', 'USD')
        self._rule('currency.decimal_places', '2', 'USD')
        self._rule('currency.rounding_mode', 'ROUND_HALF_UP', 'USD')

    def _rule(self, key, value, currency):
        latest = RuleVersion.objects.filter(
            key=key,
            scope='global',
            currency=currency,
        ).order_by('-version').first()
        return RuleVersion.objects.create(
            key=key,
            scope='global',
            currency=currency,
            version=latest.version + 1 if latest else 1,
            value={'value': value},
            changed_by=self.reviewer,
            change_reason='Approved commission test configuration',
        )

    def _commission(self):
        return calculate_commission(
            beneficiary=self.beneficiary,
            source_user=self.source_user,
            source_type='deposit',
            source_id='deposit-123',
            commission_type='referral',
            base_amount=Decimal('100.00'),
            currency='USD',
            rule_key='commission.referral.percentage',
        )

    def test_commission_uses_configured_rate_rounding_and_is_idempotent(self):
        commission = self._commission()
        retry = calculate_commission(
            beneficiary=self.beneficiary,
            source_user=self.source_user,
            source_type='deposit',
            source_id='deposit-123',
            commission_type='referral',
            base_amount=Decimal('999.00'),
            currency='USD',
            rule_key='commission.referral.percentage',
        )
        self.assertEqual(commission.pk, retry.pk)
        self.assertEqual(commission.amount, Decimal('10.00'))
        self.assertEqual(commission.rule_snapshot['base_amount'], '100.00')
        self.assertEqual(commission.status, Commission.Status.PENDING)

    def test_zero_rate_creates_nonpayable_audited_commission(self):
        self._rule('commission.zero.percentage', '0', 'USD')
        commission = calculate_commission(
            beneficiary=self.beneficiary,
            source_user=self.source_user,
            source_type='deposit',
            source_id='deposit-zero',
            commission_type='referral',
            base_amount=Decimal('100.00'),
            currency='USD',
            rule_key='commission.zero.percentage',
        )
        self.assertEqual(commission.amount, Decimal('0.00'))
        self.assertEqual(commission.status, Commission.Status.VOID)

    def test_payout_is_ledgered_once_and_same_key_replays(self):
        commission = self._commission()
        commission = approve_commission(commission_id=commission.pk, reviewer=self.reviewer)
        paid = pay_commission(
            commission_id=commission.pk,
            reviewer=self.reviewer,
            idempotency_key='commission-payout-1',
        )
        replay = pay_commission(
            commission_id=commission.pk,
            reviewer=self.reviewer,
            idempotency_key='commission-payout-1',
        )
        wallet = self.beneficiary.wallets.get(currency='USD')
        available = wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        commission.refresh_from_db()
        self.assertEqual(paid.status, Commission.Status.PAID)
        self.assertEqual(replay.pk, commission.pk)
        self.assertEqual(account_balance(available), Decimal('10.00'))
        self.assertEqual(commission.ledger_journal_id, paid.ledger_journal_id)
        self.assertEqual(paid.ledger_journal.entries.count(), 2)

    def test_admin_commission_queue_requires_explicit_permission(self):
        client = APIClient()
        client.force_authenticate(self.reviewer)
        response = client.get('/api/v1/admin/commissions/')
        self.assertEqual(response.status_code, 403)

    def test_user_commission_history_can_filter_status(self):
        self._commission()
        client = APIClient()
        client.force_authenticate(self.beneficiary)

        pending = client.get('/api/v1/commissions/?status=pending')
        paid = client.get('/api/v1/commissions/?status=paid')

        self.assertEqual(pending.data['count'], 1)
        self.assertEqual(paid.data['count'], 0)
        self.assertEqual(client.get('/api/v1/commissions/?status=unknown').status_code, 400)
