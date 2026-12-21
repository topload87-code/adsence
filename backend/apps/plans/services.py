from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.accounts.models import User
from apps.audit.services import record_event
from apps.common.exceptions import ConfigurationUnavailable, InsufficientFunds, StateConflict
from apps.plans.models import Coupon, CouponRedemption, Plan, PlanGrant, PlanSubscription
from apps.referrals.services import create_plan_referral_commissions, plan_referral_bonus_rates
from apps.wallet.models import LedgerAccount, LedgerEntry
from apps.wallet.services import (
    account_balance,
    canonical_request_hash,
    claim_idempotency,
    complete_idempotency,
    externally_funded_balance,
    lock_wallet_accounts,
    post_journal,
    system_account,
)
from apps.notifications.services import create_notification


MONEY_QUANTUM = Decimal('0.00000001')
DEPOSIT_QUANTUM = Decimal('0.01')
BILLING_PERIODS = {
    'monthly': {'label': 'Monthly', 'months': 1, 'discount_percent': Decimal('0')},
    'quarterly': {'label': 'Quarterly', 'months': 3, 'discount_percent': Decimal('10')},
    'semi_annual': {'label': 'Semi-Annual', 'months': 6, 'discount_percent': Decimal('20')},
    'annual': {'label': 'Annual', 'months': 12, 'discount_percent': Decimal('30')},
}


def active_subscriptions(*, user, now=None):
    now = now or timezone.now()
    return (
        PlanSubscription.objects
        .filter(user=user, status=PlanSubscription.Status.ACTIVE, starts_at__lte=now)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .filter(Q(grant__isnull=True) | Q(grant__status=PlanGrant.Status.ACTIVE))
    )


def pending_subscriptions(*, user, now=None):
    now = now or timezone.now()
    return (
        PlanSubscription.objects
        .filter(user=user, status=PlanSubscription.Status.ACTIVE, starts_at__gt=now)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .filter(Q(grant__isnull=True) | Q(grant__status=PlanGrant.Status.ACTIVE))
    )


def overlapping_subscriptions(*, user, starts_at, ends_at):
    return (
        PlanSubscription.objects
        .filter(user=user, status=PlanSubscription.Status.ACTIVE, starts_at__lt=ends_at)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=starts_at))
        .filter(Q(grant__isnull=True) | Q(grant__status=PlanGrant.Status.ACTIVE))
    )


def subscription_status(subscription, *, now=None):
    now = now or timezone.now()
    if subscription.status == PlanSubscription.Status.CANCELLED:
        return PlanSubscription.Status.CANCELLED
    if subscription.grant_id and subscription.grant.status != PlanGrant.Status.ACTIVE:
        return PlanSubscription.Status.CANCELLED
    if subscription.status == PlanSubscription.Status.EXPIRED or (
        subscription.ends_at is not None and subscription.ends_at <= now
    ):
        return PlanSubscription.Status.EXPIRED
    if subscription.starts_at > now:
        return 'pending'
    return PlanSubscription.Status.ACTIVE


def _billing_period_quote(*, plan, billing_period='monthly'):
    period = BILLING_PERIODS.get(billing_period)
    if period is None:
        raise ApiValidationError({
            'billing_period': 'Choose monthly, quarterly, semi-annual, or annual billing.',
        })
    features = plan.features
    duration_days = features.get('duration_days') if isinstance(features, dict) else None
    if (
        not isinstance(duration_days, int)
        or isinstance(duration_days, bool)
        or duration_days < 1
        or features.get('billing_mode') != 'one_time'
    ):
        raise ConfigurationUnavailable('Plan billing and duration rules are not configured.')
    original_price = (plan.price * period['months']).quantize(
        MONEY_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    billing_discount = (original_price * period['discount_percent'] / Decimal('100')).quantize(
        MONEY_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    return {
        'billing_period': billing_period,
        'billing_period_label': period['label'],
        'billing_period_months': period['months'],
        'duration_days': duration_days * period['months'],
        'monthly_price': plan.price,
        'original_price': original_price,
        'billing_discount_percent': period['discount_percent'],
        'billing_discount_amount': billing_discount,
        'period_price': original_price - billing_discount,
        'currency': plan.currency,
    }


def _serialize_billing_quote(quote):
    return {
        key: format(value, 'f') if isinstance(value, Decimal) else value
        for key, value in quote.items()
    }


def billing_period_options(plan):
    return [
        _serialize_billing_quote(_billing_period_quote(plan=plan, billing_period=code))
        for code in BILLING_PERIODS
    ]


def _coupon_error():
    raise ApiValidationError({'coupon_code': 'This coupon code is invalid, expired, or unavailable.'})


def _coupon_discount(*, coupon, plan, price, now):
    if not coupon.is_active or coupon.starts_at and coupon.starts_at > now or coupon.ends_at and coupon.ends_at <= now:
        _coupon_error()
    if coupon.max_uses is not None and coupon.redemptions.count() >= coupon.max_uses:
        _coupon_error()
    if coupon.discount_type == Coupon.DiscountType.FIXED:
        if coupon.currency != plan.currency:
            _coupon_error()
        discount = min(price, coupon.discount_value)
    else:
        discount = (price * coupon.discount_value / Decimal('100')).quantize(
            MONEY_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
    return min(price, discount).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def quote_coupon(*, plan, code, billing_period='monthly', now=None):
    normalized_code = (code or '').strip().upper()
    if not normalized_code:
        _coupon_error()
    coupon = Coupon.objects.filter(code=normalized_code).first()
    if coupon is None:
        _coupon_error()
    now = now or timezone.now()
    quote = _billing_period_quote(plan=plan, billing_period=billing_period)
    discount = _coupon_discount(coupon=coupon, plan=plan, price=quote['period_price'], now=now)
    serialized_quote = _serialize_billing_quote(quote)
    return {
        **serialized_quote,
        'code': coupon.code,
        'discount_type': coupon.discount_type,
        'discount_value': format(coupon.discount_value, 'f'),
        'discount_amount': format(discount, 'f'),
        'total_discount_amount': format(quote['billing_discount_amount'] + discount, 'f'),
        'final_price': format(quote['period_price'] - discount, 'f'),
    }


def _raise_insufficient_funds(*, required, available, currency):
    shortfall = required - available
    deposit_amount = shortfall.quantize(DEPOSIT_QUANTUM, rounding=ROUND_CEILING)
    raise InsufficientFunds(detail={
        'detail': f'Your deposited {currency} balance is insufficient to purchase this plan.',
        'required_amount': str(required),
        'available_amount': str(available),
        'shortfall': str(shortfall),
        'deposit_amount': str(deposit_amount),
        'currency': currency,
    })


def _plan_terms_snapshot(plan):
    return {
        'code': plan.code,
        'name': plan.name,
        'version': plan.version,
        'price': format(plan.price, 'f'),
        'currency': plan.currency,
        'features': plan.features,
    }


@transaction.atomic
def subscribe(
    *,
    user,
    plan,
    idempotency_key,
    coupon_code=None,
    billing_period='monthly',
    use_deposited_balance=True,
    request=None,
):
    user = User.objects.select_for_update().get(pk=user.pk)
    plan = Plan.objects.select_for_update().get(pk=plan.pk)
    if plan.status != Plan.Status.PUBLISHED:
        raise StateConflict('This plan is not available.')
    now = timezone.now()
    if plan.active_from and plan.active_from > now or plan.active_to and plan.active_to <= now:
        raise StateConflict('This plan is not currently available.')
    if not isinstance(plan.features, dict):
        raise ConfigurationUnavailable('Plan features are not configured correctly.')
    billing_quote = _billing_period_quote(plan=plan, billing_period=billing_period)
    referral_bonus_rates = plan_referral_bonus_rates(plan.currency)
    duration_days = billing_quote['duration_days']
    normalized_coupon_code = (coupon_code or '').strip().upper()
    record, replayed = claim_idempotency(
        scope=f'plan:subscribe:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({
            'plan_id': str(plan.pk),
            'version': plan.version,
            'coupon_code': normalized_coupon_code,
            'billing_period': billing_period,
            'use_deposited_balance': use_deposited_balance,
        }),
        actor=user,
    )
    if replayed:
        return record.result_body, record.result_status
    now = timezone.now()
    if active_subscriptions(user=user, now=now).exists() or pending_subscriptions(user=user, now=now).exists():
        raise StateConflict('An active or scheduled plan must end before a new purchase.')
    coupon = None
    coupon_discount = Decimal('0')
    if normalized_coupon_code:
        coupon = Coupon.objects.select_for_update().filter(code=normalized_coupon_code).first()
        if coupon is None:
            _coupon_error()
        coupon_discount = _coupon_discount(
            coupon=coupon,
            plan=plan,
            price=billing_quote['period_price'],
            now=now,
        )
    charged_price = billing_quote['period_price'] - coupon_discount
    total_discount = billing_quote['billing_discount_amount'] + coupon_discount
    journal = None
    if charged_price > 0:
        deposited_balance = Decimal('0')
        accounts = None
        if use_deposited_balance:
            wallet = user.wallets.filter(currency=plan.currency).first()
            if wallet is not None:
                accounts = lock_wallet_accounts(wallet)
                deposited_balance = externally_funded_balance(
                    wallet,
                    available_account=accounts[LedgerAccount.Type.AVAILABLE],
                )
        if deposited_balance < charged_price:
            _raise_insufficient_funds(
                required=charged_price,
                available=deposited_balance,
                currency=plan.currency,
            )
        available = accounts[LedgerAccount.Type.AVAILABLE]
        revenue = system_account(
            code=f'plan:revenue:{plan.currency}',
            currency=plan.currency,
            account_type=LedgerAccount.Type.REVENUE,
        )
        journal = post_journal(
            journal_type='plan_subscription',
            source_type='plan',
            source_id=plan.pk,
            actor=user,
            idempotency=record,
            lines=[
                (available, LedgerEntry.Side.DEBIT, charged_price),
                (revenue, LedgerEntry.Side.CREDIT, charged_price),
            ],
        )
    subscription = PlanSubscription.objects.create(
        user=user,
        plan=plan,
        plan_snapshot={
            **_plan_terms_snapshot(plan),
            **_serialize_billing_quote(billing_quote),
            'discount_amount': format(coupon_discount, 'f'),
            'coupon_discount_amount': format(coupon_discount, 'f'),
            'total_discount_amount': format(total_discount, 'f'),
            'charged_price': format(charged_price, 'f'),
            'coupon_code': coupon.code if coupon else None,
            'referral_bonus_rates': referral_bonus_rates,
        },
        activation_type=PlanSubscription.ActivationType.PURCHASED,
        status=PlanSubscription.Status.ACTIVE,
        starts_at=now,
        ends_at=now + timedelta(days=duration_days),
        ledger_journal=journal,
    )
    if coupon:
        CouponRedemption.objects.create(
            coupon=coupon,
            user=user,
            subscription=subscription,
            discount_amount=coupon_discount,
        )
    create_plan_referral_commissions(
        purchaser=user,
        subscription=subscription,
        base_amount=charged_price,
        currency=plan.currency,
    )
    body = {
        'id': str(subscription.pk),
        'plan': plan.code,
        'status': subscription.status,
        'starts_at': subscription.starts_at.isoformat(),
        'ends_at': subscription.ends_at.isoformat(),
        'billing_period': billing_quote['billing_period'],
        'billing_period_label': billing_quote['billing_period_label'],
        'billing_period_months': billing_quote['billing_period_months'],
        'duration_days': duration_days,
        'monthly_price': format(billing_quote['monthly_price'], 'f'),
        'original_price': format(billing_quote['original_price'], 'f'),
        'billing_discount_percent': format(billing_quote['billing_discount_percent'], 'f'),
        'billing_discount_amount': format(billing_quote['billing_discount_amount'], 'f'),
        'coupon_discount_amount': format(coupon_discount, 'f'),
        'total_discount_amount': format(total_discount, 'f'),
        'journal_id': str(journal.pk) if journal else None,
        'discount_amount': format(coupon_discount, 'f'),
        'charged_price': format(charged_price, 'f'),
        'coupon_code': coupon.code if coupon else None,
        'use_deposited_balance': use_deposited_balance,
        'currency': plan.currency,
    }
    complete_idempotency(record, status_code=201, body=body)
    record_event(
        action='plan.subscribed',
        actor=user,
        resource=subscription,
        request=request,
        metadata={
            'plan': plan.code,
            'billing_period': billing_quote['billing_period'],
            'duration_days': duration_days,
            'price': format(billing_quote['period_price'], 'f'),
            'billing_discount_amount': format(billing_quote['billing_discount_amount'], 'f'),
            'coupon_discount_amount': format(coupon_discount, 'f'),
            'total_discount_amount': format(total_discount, 'f'),
            'charged_price': format(charged_price, 'f'),
            'coupon_code': coupon.code if coupon else None,
            'use_deposited_balance': use_deposited_balance,
            'currency': plan.currency,
        },
    )
    transaction.on_commit(lambda: create_notification(
        user=user,
        code='plan.activated',
        title='Plan activated',
        message=f'Your {plan.name} plan is active.',
        event_key=f'plan-subscription:{subscription.pk}:activated',
        data={'subscription_id': str(subscription.pk), 'plan_code': plan.code},
    ))
    return body, 201


@transaction.atomic
def grant_plan(*, user, plan, granted_by, starts_at, duration_days, reason='', request=None):
    user = User.objects.select_for_update().get(pk=user.pk)
    plan = Plan.objects.select_for_update().get(pk=plan.pk)
    now = timezone.now()
    if plan.status != Plan.Status.PUBLISHED:
        raise StateConflict('This plan is not available for activation.')
    if plan.active_from and plan.active_from > now or plan.active_to and plan.active_to <= now:
        raise StateConflict('This plan is not currently available for activation.')
    if not isinstance(duration_days, int) or isinstance(duration_days, bool) or duration_days < 1:
        raise ApiValidationError({'duration_days': 'Choose a duration of at least one day.'})
    if not isinstance(plan.features, dict):
        raise ConfigurationUnavailable('Plan features are not configured correctly.')

    ends_at = starts_at + timedelta(days=duration_days)
    duplicate = overlapping_subscriptions(
        user=user,
        starts_at=starts_at,
        ends_at=ends_at,
    ).exists()
    if duplicate:
        raise StateConflict('This user already has an overlapping plan subscription.')

    grant = PlanGrant.objects.create(
        user=user,
        plan=plan,
        granted_by=granted_by,
        starts_at=starts_at,
        ends_at=ends_at,
        duration_days=duration_days,
        reason=reason.strip(),
    )
    subscription = PlanSubscription.objects.create(
        user=user,
        plan=plan,
        plan_snapshot=_plan_terms_snapshot(plan),
        activation_type=PlanSubscription.ActivationType.ADMIN_GRANT,
        grant=grant,
        status=PlanSubscription.Status.ACTIVE,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    record_event(
        action='plan.admin_grant.created',
        actor=granted_by,
        resource=grant,
        request=request,
        metadata={
            'user_id': str(user.pk),
            'plan_id': str(plan.pk),
            'plan_code': plan.code,
            'subscription_id': str(subscription.pk),
            'starts_at': starts_at.isoformat(),
            'ends_at': ends_at.isoformat(),
            'duration_days': duration_days,
            'reason': grant.reason,
        },
    )
    transaction.on_commit(lambda: create_notification(
        user=user,
        code='plan.gifted',
        title='Gifted plan activated',
        message=f'A complimentary {plan.name} plan was granted to your account.',
        event_key=f'plan-grant:{grant.pk}:created',
        data={'grant_id': str(grant.pk), 'subscription_id': str(subscription.pk), 'plan_code': plan.code},
    ))
    return grant, subscription


@transaction.atomic
def revoke_plan_grant(*, grant_id, revoked_by, reason='', request=None):
    grant = PlanGrant.objects.select_for_update().get(pk=grant_id)
    if grant.status != PlanGrant.Status.ACTIVE:
        raise StateConflict('This complimentary plan grant has already been revoked.')
    subscription = PlanSubscription.objects.select_for_update().get(grant=grant)
    now = timezone.now()
    grant.status = PlanGrant.Status.REVOKED
    grant.revoked_at = now
    grant.revoked_by = revoked_by
    grant.revoke_reason = reason.strip()
    grant.save(update_fields=['status', 'revoked_at', 'revoked_by', 'revoke_reason'])
    if subscription.status == PlanSubscription.Status.ACTIVE:
        subscription.status = PlanSubscription.Status.CANCELLED
        subscription.save(update_fields=['status'])
    record_event(
        action='plan.admin_grant.revoked',
        actor=revoked_by,
        resource=grant,
        request=request,
        metadata={
            'user_id': str(grant.user_id),
            'plan_id': str(grant.plan_id),
            'subscription_id': str(subscription.pk),
            'reason': grant.revoke_reason,
        },
    )
    transaction.on_commit(lambda: create_notification(
        user=grant.user,
        code='plan.grant_revoked',
        title='Gifted plan revoked',
        message='Your complimentary plan grant was revoked.',
        event_key=f'plan-grant:{grant.pk}:revoked',
        data={'grant_id': str(grant.pk), 'subscription_id': str(subscription.pk)},
    ))
    return grant
