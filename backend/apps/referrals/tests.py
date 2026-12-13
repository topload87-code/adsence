from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase

from apps.accounts.models import User
from apps.referrals.models import Referral, ReferralCode
from apps.referrals.services import award_signup_bonus
from apps.wallet.models import LedgerAccount, LedgerJournal
from apps.wallet.services import account_balance, ensure_wallet


class ReferralProtectionTests(TestCase):
    def setUp(self):
        self.referrer = User.objects.create_user(
            email='referrer-protection@example.com',
            password='StrongPassphrase#2026',
            first_name='Referral',
            last_name='Referrer',
        )
        self.referred = User.objects.create_user(
            email='referred-protection@example.com',
            password='StrongPassphrase#2026',
            first_name='Referral',
            last_name='Referred',
        )
        ReferralCode.objects.create(user=self.referrer, code='referral-protection')
        self.referral = Referral.objects.create(
            referrer=self.referrer,
            referred_user=self.referred,
            referral_code_snapshot='referral-protection',
            status=Referral.Status.ACTIVE,
        )

    def test_duplicate_signup_reward_creates_one_journal(self):
        first = award_signup_bonus(referral=self.referral)
        second = award_signup_bonus(referral=self.referral)

        self.assertEqual(first.pk, second.pk)
        journals = LedgerJournal.objects.filter(
            journal_type='referral_signup_bonus',
            source_type='referral',
            source_id=str(self.referral.pk),
        )
        self.assertEqual(journals.count(), 1)

    def test_legitimate_referral_still_receives_signup_reward(self):
        award_signup_bonus(referral=self.referral)

        referrer_wallet = ensure_wallet(self.referrer, 'USD')
        referred_wallet = ensure_wallet(self.referred, 'USD')
        referrer_available = referrer_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        referred_available = referred_wallet.ledger_accounts.get(account_type=LedgerAccount.Type.AVAILABLE)
        self.assertEqual(account_balance(referrer_available), Decimal('0.50000000'))
        self.assertEqual(account_balance(referred_available), Decimal('0.50000000'))


class ConcurrentReferralProtectionTests(TransactionTestCase):
    reset_sequences = True

    def test_concurrent_signup_reward_requests_create_one_journal(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Concurrent reward verification requires PostgreSQL.')
        referrer = User.objects.create_user(
            email='concurrent-referrer@example.com',
            password='StrongPassphrase#2026',
            first_name='Concurrent',
            last_name='Referrer',
        )
        referred = User.objects.create_user(
            email='concurrent-referred@example.com',
            password='StrongPassphrase#2026',
            first_name='Concurrent',
            last_name='Referred',
        )
        ReferralCode.objects.create(user=referrer, code='concurrent-referral')
        referral = Referral.objects.create(
            referrer=referrer,
            referred_user=referred,
            referral_code_snapshot='concurrent-referral',
            status=Referral.Status.ACTIVE,
        )

        def award():
            close_old_connections()
            try:
                with transaction.atomic():
                    return award_signup_bonus(referral=referral)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: award(), range(2)))

        ids = {journal.pk for journal in results if journal is not None}
        self.assertEqual(len(ids), 1)
        self.assertEqual(
            LedgerJournal.objects.filter(
                journal_type='referral_signup_bonus',
                source_type='referral',
                source_id=str(referral.pk),
            ).count(),
            1,
        )
