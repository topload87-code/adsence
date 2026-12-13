from decimal import Decimal

from django.db import transaction

from apps.audit.services import record_event
from apps.business_rules.services import get_decimal_rule
from apps.commissions.services import calculate_commission
from apps.common.exceptions import ConfigurationUnavailable
from apps.notifications.services import create_notification
from apps.referrals.models import Referral
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import ensure_wallet, lock_wallet_accounts, post_journal, system_account

SIGNUP_BONUS = Decimal('0.50')
PLAN_REFERRAL_LEVEL_RULES = (
    (1, 'commission.plan_referral.level_1.percentage'),
    (2, 'commission.plan_referral.level_2.percentage'),
    (3, 'commission.plan_referral.level_3.percentage'),
)


def plan_referral_bonus_rates(currency):
    rates = []
    total = Decimal('0')
    for level, rule_key in PLAN_REFERRAL_LEVEL_RULES:
        rate, _ = get_decimal_rule(rule_key, currency)
        if rate < 0 or rate > 100:
            raise ConfigurationUnavailable(f'The configured plan referral rate for level {level} is invalid.')
        total += rate
        rates.append({'level': level, 'percentage': format(rate, 'f')})
    if total > 100:
        raise ConfigurationUnavailable('The combined plan referral rates may not exceed 100%.')
    return rates


@transaction.atomic
def create_plan_referral_commissions(*, purchaser, subscription, base_amount, currency):
    rates = plan_referral_bonus_rates(currency)
    if Decimal(str(base_amount)) <= 0:
        return []

    commissions = []
    downstream_id = purchaser.pk
    visited_user_ids = {purchaser.pk}
    for level, rule_key in PLAN_REFERRAL_LEVEL_RULES:
        referral = Referral.objects.select_for_update().select_related('referrer').filter(
            referred_user_id=downstream_id,
            status=Referral.Status.ACTIVE,
        ).first()
        if referral is None:
            break
        beneficiary = referral.referrer
        if beneficiary.status != beneficiary.Status.ACTIVE or beneficiary.pk in visited_user_ids:
            break
        commissions.append(calculate_commission(
            beneficiary=beneficiary,
            source_user=purchaser,
            source_type='plan_subscription',
            source_id=subscription.pk,
            commission_type=f'plan_referral_level_{level}',
            base_amount=base_amount,
            currency=currency,
            rule_key=rule_key,
        ))
        visited_user_ids.add(beneficiary.pk)
        downstream_id = beneficiary.pk
    return commissions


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
