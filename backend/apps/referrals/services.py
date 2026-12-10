from decimal import Decimal

from django.db import transaction

from apps.audit.services import record_event
from apps.notifications.services import create_notification
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import ensure_wallet, lock_wallet_accounts, post_journal, system_account

SIGNUP_BONUS = Decimal('0.50')


@transaction.atomic
def award_signup_bonus(*, referral, request=None):
    existing = LedgerJournal.objects.filter(
        journal_type='referral_signup_bonus',
        source_type='referral',
        source_id=str(referral.pk),
        state=LedgerJournal.State.POSTED,
    ).first()
    if existing is not None:
        return existing
    wallets = {
        referral.referrer_id: ensure_wallet(referral.referrer, 'USD'),
        referral.referred_user_id: ensure_wallet(referral.referred_user, 'USD'),
    }
    accounts = {
        user_id: lock_wallet_accounts(wallets[user_id])
        for user_id in sorted(wallets, key=str)
    }
    expense = system_account(
        code='referral:signup-expense:USD',
        currency='USD',
        account_type=LedgerAccount.Type.EXPENSE,
    )
    journal = post_journal(
        journal_type='referral_signup_bonus',
        source_type='referral',
        source_id=referral.pk,
        actor=referral.referred_user,
        lines=[
            (expense, LedgerEntry.Side.DEBIT, SIGNUP_BONUS * 2),
            (accounts[referral.referrer_id][LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, SIGNUP_BONUS),
            (accounts[referral.referred_user_id][LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, SIGNUP_BONUS),
        ],
    )
    record_event(
        action='referral.signup_bonus.paid',
        actor=referral.referred_user,
        resource=referral,
        request=request,
        metadata={
            'referrer_reward': str(SIGNUP_BONUS),
            'referred_user_reward': str(SIGNUP_BONUS),
            'currency': 'USD',
            'journal_id': str(journal.pk),
        },
    )
    transaction.on_commit(lambda: create_notification(
        user=referral.referrer,
        code='referral.reward',
        title='Referral reward',
        message='A signup referral reward was added to your wallet.',
        event_key=f'referral:{referral.pk}:signup-referrer',
    ))
    transaction.on_commit(lambda: create_notification(
        user=referral.referred_user,
        code='referral.signup_reward',
        title='Referral signup reward',
        message='Your signup referral reward was added to your wallet.',
        event_key=f'referral:{referral.pk}:signup-referred',
    ))
    return journal
