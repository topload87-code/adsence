import hashlib
import hmac
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, dumps, loads
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Q
from django.db.models import Sum
from django.http import Http404
from django.utils import timezone
from urllib.parse import urlsplit

from apps.audit.services import record_event
from apps.business_rules.services import get_decimal_rule, get_rule
from apps.common.exceptions import ConfigurationUnavailable, InsufficientFunds, StateConflict
from apps.plans.models import PlanSubscription
from apps.plans.services import active_subscriptions
from apps.ptc.models import Advertisement, PTCClick
from apps.referrals.models import Referral
from apps.wallet.models import LedgerAccount, LedgerEntry, LedgerJournal
from apps.wallet.services import (
    account_balance,
    canonical_request_hash,
    claim_idempotency,
    complete_idempotency,
    ensure_wallet,
    lock_wallet_accounts,
    post_journal,
    system_account,
)

FREE_PTC_VIEWS = 42
CLICK_EXPIRY_GRACE_SECONDS = 60
REFERRAL_PTC_REWARD = Decimal('0.001')
ADVERTISEMENT_QUOTE_TTL_SECONDS = 900
ADVERTISEMENT_QUOTE_SALT = 'apps.ptc.advertisement-budget-quote'


def _decimal(value, field='amount'):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({field: 'Enter a valid decimal amount.'})
    if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -8 or amount >= Decimal('1000000000000'):
        raise ValidationError({field: 'Amount must be positive with no more than 8 decimal places.'})
    return amount


def _positive_integer(value, field, maximum):
    if isinstance(value, bool):
        raise ValidationError({field: f'Enter a whole number between 1 and {maximum}.'})
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if not isinstance(value, int) or value < 1 or value > maximum:
        raise ValidationError({field: f'Enter a whole number between 1 and {maximum}.'})
    return value


def validate_advertisement_destination_url(value):
    destination_url = str(value or '').strip()
    try:
        URLValidator(schemes=['http', 'https'])(destination_url)
        parsed = urlsplit(destination_url)
    except (ValidationError, ValueError):
        raise ValidationError({'destination_url': 'Enter a valid HTTP or HTTPS destination URL.'})
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValidationError({'destination_url': 'Enter a public destination URL without embedded credentials.'})
    if len(destination_url) > 2048:
        raise ValidationError({'destination_url': 'Destination URLs may not exceed 2048 characters.'})
    return destination_url


def _quote_rule_versions(quote):
    return {
        'minimum_budget': quote['minimum_budget_rule'].version,
        'maximum_budget': quote['maximum_budget_rule'].version,
        'currency_precision': quote['precision_rule'].version,
        'allowed_durations': quote['durations_rule'].version,
        'funding_policy': quote['funding_rule'].version,
    }


def issue_advertisement_quote_token(*, user, quote):
    return dumps({
        'user_id': str(user.pk),
        'currency': quote['currency'],
        'budget': str(quote['requested_budget']),
        'reward_per_view': str(quote['reward_per_view']),
        'duration_seconds': quote['duration_seconds'],
        'rule_versions': _quote_rule_versions(quote),
    }, salt=ADVERTISEMENT_QUOTE_SALT)


def validate_advertisement_quote_token(*, token, user, quote):
    try:
        signed_quote = loads(
            str(token or ''),
            salt=ADVERTISEMENT_QUOTE_SALT,
            max_age=ADVERTISEMENT_QUOTE_TTL_SECONDS,
        )
    except (BadSignature, SignatureExpired):
        raise StateConflict('The advertisement quote expired or is invalid. Calculate a new quote.')
    expected = {
        'user_id': str(user.pk),
        'currency': quote['currency'],
        'budget': str(quote['requested_budget']),
        'reward_per_view': str(quote['reward_per_view']),
        'duration_seconds': quote['duration_seconds'],
        'rule_versions': _quote_rule_versions(quote),
    }
    if signed_quote != expected:
        raise StateConflict('The advertisement quote or business rules changed. Calculate a new quote.')


def quote_advertisement_budget(*, currency, budget, reward_per_view, duration_seconds):
    currency = str(currency).upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValidationError({'currency': 'A supported three-letter currency is required.'})
    budget = _decimal(budget, 'budget')
    reward = _decimal(reward_per_view, 'reward_per_view')
    duration = _positive_integer(duration_seconds, 'duration_seconds', 3600)

    minimum, minimum_rule = get_decimal_rule('ptc.advertisement.minimum_budget', currency)
    maximum, maximum_rule = get_decimal_rule('ptc.advertisement.maximum_budget', currency)
    precision, precision_rule = get_decimal_rule('currency.decimal_places', currency)
    durations_rule = get_rule('ptc.advertisement.allowed_durations')
    funding_rule = get_rule('ptc.funding_policy')
    allowed_durations = durations_rule.value.get('value') if isinstance(durations_rule.value, dict) else durations_rule.value
    funding_policy = funding_rule.value.get('value') if isinstance(funding_rule.value, dict) else funding_rule.value
    if not isinstance(allowed_durations, list) or funding_policy != 'reserve_on_submission':
        raise ConfigurationUnavailable('PTC advertisement duration or funding rules are not configured.')
    if budget < minimum or budget > maximum:
        raise ValidationError({'budget': f'Budget must be between {minimum} and {maximum} {currency}.'})
    if precision != precision.to_integral_value() or precision < 0 or precision > 8:
        raise ConfigurationUnavailable('Currency precision configuration is invalid.')
    quantum = Decimal(1).scaleb(-int(precision))
    if budget != budget.quantize(quantum):
        raise ValidationError({'budget': f'Budget supports at most {int(precision)} decimal places.'})
    if reward != reward.quantize(quantum):
        raise ValidationError({'reward_per_view': f'Reward supports at most {int(precision)} decimal places.'})
    if duration not in allowed_durations:
        raise ValidationError({'duration_seconds': 'This advertisement duration is not allowed.'})

    budget = budget.quantize(quantum)
    reward = reward.quantize(quantum)
    max_impressions = int(budget // reward)
    if max_impressions < 1:
        raise ValidationError({'budget': 'The budget must cover at least one view reward.'})
    if max_impressions > 1_000_000:
        raise ValidationError({'reward_per_view': 'This budget and reward combination allows too many views.'})
    max_spend = (reward * max_impressions).quantize(quantum)
    unallocated_budget = (budget - max_spend).quantize(quantum)
    return {
        'currency': currency,
        'requested_budget': budget,
        'reward_per_view': reward,
        'max_impressions': max_impressions,
        'max_spend': max_spend,
        'unallocated_budget': unallocated_budget,
        'duration_seconds': duration,
        'currency_precision': int(precision),
        'minimum_budget': minimum,
        'minimum_budget_rule': minimum_rule,
        'maximum_budget': maximum,
        'maximum_budget_rule': maximum_rule,
        'precision_rule': precision_rule,
        'durations_rule': durations_rule,
        'funding_rule': funding_rule,
    }


@transaction.atomic
def create_platform_advertisement(*, user, payload, request=None):
    title = str(payload.get('title', '')).strip()
    destination_url = validate_advertisement_destination_url(payload.get('destination_url'))
    description = str(payload.get('description', '')).strip()
    if len(title) < 3 or len(title) > 160:
        raise ValidationError({'title': 'A title of 3-160 characters is required.'})
    if len(description) > 10000:
        raise ValidationError({'description': 'Descriptions may not exceed 10000 characters.'})
    reward = _decimal(payload.get('reward_per_view'), 'reward_per_view')
    budget = _decimal(payload.get('budget'), 'budget')
    duration = _positive_integer(payload.get('duration_seconds'), 'duration_seconds', 3600)
    max_impressions = _positive_integer(payload.get('max_impressions'), 'max_impressions', 1000000)
    if budget < reward:
        raise ValidationError({'budget': 'The total budget must cover at least one view reward.'})
    ad = Advertisement.objects.create(
        owner=user,
        title=title,
        description=description,
        destination_url=destination_url,
        duration_seconds=duration,
        budget=budget,
        currency='USD',
        is_platform_campaign=True,
        reward_per_view=reward,
        max_impressions=max_impressions,
        status=Advertisement.Status.ACTIVE,
        approved_by=user,
        starts_at=timezone.now(),
    )
    record_event(
        action='ptc.platform_advertisement.created',
        actor=user,
        resource=ad,
        request=request,
        metadata={
            'reward_per_view': str(reward),
            'budget': str(budget),
            'max_impressions': max_impressions,
            'duration_seconds': duration,
        },
    )
    return ad


def _claim_token(click_id):
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f'ptc-click:{click_id}'.encode(),
        hashlib.sha256,
    ).hexdigest()


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _subscription_features(subscription):
    snapshot = subscription.plan_snapshot
    features = snapshot.get('features') if isinstance(snapshot, dict) else None
    if not isinstance(features, dict) or not features:
        return subscription.plan.features
    return features


def click_access_summary(*, user, now=None):
    now = now or timezone.now()
    active_view = PTCClick.objects.filter(
        user=user,
        status=PTCClick.Status.STARTED,
        expires_at__gt=now,
    ).exists()
    subscriptions = list(active_subscriptions(user=user, now=now).select_related('plan'))
    completed = PTCClick.objects.filter(user=user, status=PTCClick.Status.COMPLETED)
    completed_today = completed.filter(completed_at__date=timezone.localdate(now)).count()
    if subscriptions:
        limits = []
        for subscription in subscriptions:
            features = _subscription_features(subscription)
            limit = features.get('daily_limit') if isinstance(features, dict) else None
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                raise ConfigurationUnavailable('The active plan daily click limit is not configured correctly.')
            limits.append(limit)
        daily_limit = max(limits)
        return {
            'mode': 'plan',
            'daily_limit': daily_limit,
            'completed_today': completed_today,
            'remaining_today': max(0, daily_limit - completed_today),
            'free_views_remaining': 0,
            'requires_plan': False,
            'active_view': active_view,
        }

    has_purchased_plan = PlanSubscription.objects.filter(user=user).exists()
    completed_total = completed.count()
    free_remaining = max(0, FREE_PTC_VIEWS - completed_total) if not has_purchased_plan else 0
    return {
        'mode': 'free' if free_remaining else 'plan_required',
        'daily_limit': None,
        'completed_today': completed_today,
        'remaining_today': free_remaining,
        'free_views_remaining': free_remaining,
        'requires_plan': free_remaining == 0,
        'active_view': active_view,
    }


def _enforce_daily_plan_limit(*, user, now):
    subscriptions = list(
        active_subscriptions(user=user, now=now)
        .select_for_update(of=('self',))
        .select_related('plan')
        .order_by('pk')
    )
    completed = PTCClick.objects.filter(user=user, status=PTCClick.Status.COMPLETED)
    if subscriptions:
        limits = []
        for subscription in subscriptions:
            features = _subscription_features(subscription)
            limit = features.get('daily_limit') if isinstance(features, dict) else None
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                raise ConfigurationUnavailable('The active plan daily click limit is not configured correctly.')
            limits.append(limit)
        daily_limit = max(limits)
        daily_clicks = completed.filter(completed_at__date=timezone.localdate(now)).count()
        if daily_clicks >= daily_limit:
            raise StateConflict(f'Your active plan allows up to {daily_limit} PTC clicks per day.')
        return
    if PlanSubscription.objects.filter(user=user).exists():
        raise StateConflict('An active plan is required to continue viewing advertisements.')
    if completed.count() >= FREE_PTC_VIEWS:
        raise StateConflict('Your 42 free advertisement views are used. Purchase a plan to continue.')


def _journal_movement(*, journal, account):
    entries = LedgerEntry.objects.filter(journal=journal, account=account)
    credits = entries.filter(side=LedgerEntry.Side.CREDIT).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    debits = entries.filter(side=LedgerEntry.Side.DEBIT).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    return credits - debits


def _release_unspent_campaign_budget(*, ad, actor, now):
    if ad.is_platform_campaign or ad.status != Advertisement.Status.ENDED:
        return None
    if ad.clicks.filter(
        status=PTCClick.Status.STARTED,
        expires_at__gt=now,
    ).exists():
        return None
    if ad.funding_journal_id is None or ad.funding_journal.state != LedgerJournal.State.POSTED:
        raise StateConflict('The advertisement funding journal is unavailable; reserved funds were not changed.')

    wallet = ad.owner.wallets.filter(currency=ad.currency).first()
    if wallet is None:
        raise StateConflict('The advertiser wallet is unavailable; reserved funds were not changed.')
    accounts = lock_wallet_accounts(wallet)
    reserved = accounts[LedgerAccount.Type.RESERVED]
    available = accounts[LedgerAccount.Type.AVAILABLE]

    funded = _journal_movement(journal=ad.funding_journal, account=reserved)
    if funded != ad.budget:
        raise StateConflict('The advertisement reserve does not match its funding journal.')

    completed_clicks = list(
        ad.clicks.filter(status=PTCClick.Status.COMPLETED).select_related('ledger_journal'),
    )
    spent = Decimal('0')
    for click in completed_clicks:
        if click.advertiser_charge is None or click.ledger_journal_id is None:
            raise StateConflict('A completed advertisement view is missing its ledger record.')
        if click.ledger_journal.state != LedgerJournal.State.POSTED:
            raise StateConflict('A completed advertisement view has an unposted ledger record.')
        click_debit = _journal_movement(journal=click.ledger_journal, account=reserved) * -1
        if click_debit != click.advertiser_charge:
            raise StateConflict('Advertisement charges do not match the view ledger history.')
        spent += click.advertiser_charge

    release_journals = list(
        LedgerJournal.objects.filter(
            journal_type='ptc_ad_budget_release',
            source_type='ptc_advertisement_completion',
            source_id=str(ad.pk),
            state=LedgerJournal.State.POSTED,
        ),
    )
    released = sum(
        (_journal_movement(journal=journal, account=reserved) * -1 for journal in release_journals),
        Decimal('0'),
    )
    remaining = funded - spent - released
    if remaining < 0:
        raise StateConflict('The campaign ledger shows more spending or releases than its funded budget.')
    if remaining == 0:
        return None
    if account_balance(reserved) < remaining:
        raise StateConflict('The reserved wallet balance is insufficient; no refund was issued.')

    release_journal = post_journal(
        journal_type='ptc_ad_budget_release',
        source_type='ptc_advertisement_completion',
        source_id=ad.pk,
        actor=actor,
        lines=[
            (reserved, LedgerEntry.Side.DEBIT, remaining),
            (available, LedgerEntry.Side.CREDIT, remaining),
        ],
    )
    ad.rule_snapshot = {
        **ad.rule_snapshot,
        'unspent_budget_released': str(ad.budget - spent),
        'release_journal': str(release_journal.pk),
    }
    ad.save(update_fields=['rule_snapshot', 'updated_at'])
    return release_journal


@transaction.atomic
def _expire_stale_clicks(*, now, user=None, advertisement_id=None, actor=None):
    started = PTCClick.objects.select_for_update().filter(status=PTCClick.Status.STARTED)
    if user is not None:
        started = started.filter(user=user)
    if advertisement_id is not None:
        started = started.filter(advertisement_id=advertisement_id)
    if user is None and advertisement_id is None:
        raise ValueError('A user or advertisement is required to expire stale clicks.')
    started = started.order_by('pk')
    stale = [
        click
        for click in started
        if now >= (
            click.expires_at
            or click.started_at + timedelta(
                seconds=click.advertisement.duration_seconds + CLICK_EXPIRY_GRACE_SECONDS,
            )
        )
    ]
    stale_ids = [click.pk for click in stale]
    if stale_ids:
        PTCClick.objects.filter(pk__in=stale_ids).update(status=PTCClick.Status.EXPIRED)
        for ad_id in sorted({click.advertisement_id for click in stale}, key=str):
            ad = Advertisement.objects.select_for_update(of=('self',)).select_related('funding_journal').filter(pk=ad_id).first()
            if ad is not None:
                _release_unspent_campaign_budget(ad=ad, actor=actor or user, now=now)
    return stale_ids


@transaction.atomic
def create_advertisement(*, user, payload, idempotency_key, request=None):
    currency = str(payload.get('currency', '')).upper()
    budget = _decimal(payload.get('budget'), 'budget')
    reward = _decimal(payload.get('reward_per_view'), 'reward_per_view')
    duration = _positive_integer(
        payload.get('duration_seconds', payload.get('duration')),
        'duration_seconds',
        3600,
    )
    title = str(payload.get('title', '')).strip()
    destination_url = validate_advertisement_destination_url(payload.get('destination_url') or payload.get('url'))
    description = str(payload.get('description', '')).strip()
    if len(title) < 3 or len(title) > 160:
        raise ValidationError({'title': 'A title of 3-160 characters is required.'})
    if len(description) > 2000:
        raise ValidationError({'description': 'Descriptions may not exceed 2000 characters.'})
    quote_token = str(payload.get('quote_token', '')).strip()
    record, replayed = claim_idempotency(
        scope=f'ptc:advertisement:create:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({
            'title': title,
            'description': description,
            'destination_url': destination_url,
            'duration_seconds': duration,
            'budget': str(budget),
            'reward_per_view': str(reward),
            'currency': currency,
            'quote_token': quote_token,
        }),
        actor=user,
    )
    if replayed:
        ad = Advertisement.objects.filter(pk=record.result_body['advertisement_id'], owner=user).first()
        if ad is None:
            raise StateConflict('The original advertisement is unavailable.')
        return ad
    quote = quote_advertisement_budget(
        currency=currency,
        budget=budget,
        reward_per_view=reward,
        duration_seconds=duration,
    )
    validate_advertisement_quote_token(token=quote_token, user=user, quote=quote)
    duration = quote['duration_seconds']
    precision = quote['currency_precision']
    minimum_rule = quote['minimum_budget_rule']
    maximum_rule = quote['maximum_budget_rule']
    precision_rule = quote['precision_rule']
    durations_rule = quote['durations_rule']
    funding_rule = quote['funding_rule']
    wallet = user.wallets.filter(currency=currency).first()
    if wallet is None:
        raise InsufficientFunds()
    accounts = lock_wallet_accounts(wallet)
    available = accounts[LedgerAccount.Type.AVAILABLE]
    reserved = accounts[LedgerAccount.Type.RESERVED]
    if account_balance(available) < budget:
        raise InsufficientFunds()
    ad = Advertisement.objects.create(
        owner=user,
        title=title,
        description=description,
        destination_url=destination_url,
        duration_seconds=duration,
        budget=budget,
        currency=currency,
        reward_per_view=reward,
        max_impressions=quote['max_impressions'],
        rule_snapshot={
            'minimum_budget': str(quote['minimum_budget']),
            'minimum_budget_version': minimum_rule.version,
            'maximum_budget': str(quote['maximum_budget']),
            'maximum_budget_version': maximum_rule.version,
            'allowed_durations_version': durations_rule.version,
            'funding_policy_version': funding_rule.version,
            'currency_precision': int(precision),
            'currency_precision_version': precision_rule.version,
            'reward_per_view': str(reward),
            'max_impressions': quote['max_impressions'],
            'max_spend': str(quote['max_spend']),
            'unallocated_budget': str(quote['unallocated_budget']),
        },
    )
    journal = post_journal(
        journal_type='ptc_ad_budget_reservation',
        source_type='ptc_advertisement',
        source_id=ad.pk,
        actor=user,
        idempotency=record,
        lines=[
            (available, LedgerEntry.Side.DEBIT, budget),
            (reserved, LedgerEntry.Side.CREDIT, budget),
        ],
    )
    ad.funding_journal = journal
    ad.save(update_fields=['funding_journal'])
    complete_idempotency(
        record,
        status_code=201,
        body={'advertisement_id': str(ad.pk)},
    )
    record_event(
        action='ptc.advertisement.submitted',
        actor=user,
        resource=ad,
        request=request,
        metadata={'budget': str(budget), 'currency': currency, 'funding_journal': str(journal.pk)},
    )
    return ad


@transaction.atomic
def start_click(*, user, advertisement_id, idempotency_key, request=None):
    record, replayed = claim_idempotency(
        scope=f'ptc:click:start:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({'advertisement_id': str(advertisement_id)}),
        actor=user,
    )
    if replayed:
        click = PTCClick.objects.filter(pk=record.result_body['click_id'], user=user).select_related('advertisement').first()
        if click is None:
            raise StateConflict('The original click session is unavailable.')
        return {
            'id': str(click.pk),
            'advertisement_id': str(click.advertisement_id),
            'claim_token': _claim_token(click.pk),
            'started_at': click.started_at,
            'duration_seconds': click.advertisement.duration_seconds,
        }, record.result_status
    User = get_user_model()
    User.objects.select_for_update().get(pk=user.pk)
    now = timezone.now()
    _expire_stale_clicks(user=user, now=now, actor=user)
    if PTCClick.objects.filter(user=user, status=PTCClick.Status.STARTED).exists():
        raise StateConflict('Finish the current advertisement view before starting another.')
    _expire_stale_clicks(advertisement_id=advertisement_id, now=now, actor=user)
    ad = Advertisement.objects.select_for_update(of=('self',)).select_related('funding_journal').filter(
        pk=advertisement_id,
        status=Advertisement.Status.ACTIVE,
    ).first()
    if ad is None or ad.owner_id == user.pk:
        raise StateConflict('This advertisement is not eligible for viewing.')
    now = timezone.now()
    if ad.starts_at and ad.starts_at > now or ad.ends_at and ad.ends_at <= now:
        raise StateConflict('This advertisement is not currently active.')
    if not ad.is_platform_campaign and (
        ad.funding_journal_id is None
        or ad.funding_journal.state != LedgerJournal.State.POSTED
    ):
        raise StateConflict('This advertisement has no verified campaign funding.')
    if PTCClick.objects.filter(
        user=user,
        advertisement=ad,
        status=PTCClick.Status.COMPLETED,
    ).exists():
        raise StateConflict('Each advertisement can only be viewed once per account.')
    if ad.is_platform_campaign:
        completed_views = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
        active_views = ad.clicks.filter(
            status=PTCClick.Status.STARTED,
            expires_at__gt=now,
        ).count()
        spent = ad.clicks.filter(status=PTCClick.Status.COMPLETED).aggregate(
            total=Sum('advertiser_charge'),
        )['total'] or Decimal('0')
        reserved_budget = ad.reward_per_view * (active_views + 1)
        if (
            completed_views + active_views >= ad.max_impressions
            or spent + reserved_budget > ad.budget
        ):
            raise StateConflict('This advertisement has reached its campaign limits.')
    elif ad.reward_per_view is not None:
        completed_views = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
        active_views = ad.clicks.filter(
            status=PTCClick.Status.STARTED,
            expires_at__gt=now,
        ).count()
        spent = ad.clicks.filter(status=PTCClick.Status.COMPLETED).aggregate(
            total=Sum('advertiser_charge'),
        )['total'] or Decimal('0')
        reserved_for_active_views = ad.reward_per_view * (active_views + 1)
        if (
            (ad.max_impressions is not None and completed_views + active_views >= ad.max_impressions)
            or spent + reserved_for_active_views > ad.budget
        ):
            raise StateConflict('This advertisement has reached its campaign limits.')
    else:
        charge, _ = get_decimal_rule('ptc.click.advertiser_charge', ad.currency)
        completed_views = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
        active_views = ad.clicks.filter(
            status=PTCClick.Status.STARTED,
            expires_at__gt=now,
        ).count()
        spent = ad.clicks.filter(status=PTCClick.Status.COMPLETED).aggregate(
            total=Sum('advertiser_charge'),
        )['total'] or Decimal('0')
        if (
            (ad.max_impressions is not None and completed_views + active_views >= ad.max_impressions)
            or spent + charge * (active_views + 1) > ad.budget
        ):
            raise StateConflict('This advertisement has reached its campaign limits.')
    _enforce_daily_plan_limit(user=user, now=now)
    click_id = uuid.uuid4()
    token = _claim_token(click_id)
    click = PTCClick.objects.create(
        id=click_id,
        user=user,
        advertisement=ad,
        status=PTCClick.Status.STARTED,
        claim_token_hash=_token_hash(token),
        started_at=now,
        expires_at=now + timedelta(
            seconds=ad.duration_seconds + CLICK_EXPIRY_GRACE_SECONDS,
        ),
        currency=ad.currency,
    )
    complete_idempotency(record, status_code=201, body={'click_id': str(click.pk)})
    return {
        'id': str(click.pk),
        'advertisement_id': str(ad.pk),
        'claim_token': _claim_token(click.pk),
        'started_at': click.started_at,
        'duration_seconds': ad.duration_seconds,
    }, 201


def complete_click(*, user, click_id, claim_token, idempotency_key, request=None):
    advertisement_id = PTCClick.objects.filter(
        pk=click_id,
        user=user,
    ).values_list('advertisement_id', flat=True).first()
    if advertisement_id is None:
        raise StateConflict('This click session is unavailable.')
    _expire_stale_clicks(
        advertisement_id=advertisement_id,
        now=timezone.now(),
        actor=user,
    )
    result = _complete_click_transaction(
        user=user,
        click_id=click_id,
        claim_token=claim_token,
        idempotency_key=idempotency_key,
        request=request,
    )
    if result is None:
        raise StateConflict('This click session has expired.')
    return result


@transaction.atomic
def cancel_click(*, user, click_id, claim_token):
    User = get_user_model()
    User.objects.select_for_update().get(pk=user.pk)
    click = PTCClick.objects.select_for_update().filter(
        pk=click_id,
        user=user,
    ).first()
    if click is None:
        raise StateConflict('This click session is unavailable.')
    if not hmac.compare_digest(click.claim_token_hash, _token_hash(str(claim_token))):
        raise ValidationError({'claim_token': 'The click claim token is invalid.'})
    if click.status == PTCClick.Status.STARTED:
        click.status = PTCClick.Status.EXPIRED
        click.save(update_fields=['status'])
        ad = Advertisement.objects.select_for_update(of=('self',)).select_related(
            'funding_journal',
        ).filter(pk=click.advertisement_id).first()
        if ad is not None:
            _release_unspent_campaign_budget(ad=ad, actor=user, now=timezone.now())
    elif click.status != PTCClick.Status.EXPIRED:
        raise StateConflict('This click session cannot be cancelled.')
    return {'id': str(click.pk), 'status': click.status}, 200


@transaction.atomic
def _complete_click_transaction(*, user, click_id, claim_token, idempotency_key, request=None):
    User = get_user_model()
    User.objects.select_for_update().get(pk=user.pk)
    click = PTCClick.objects.select_for_update().filter(
        pk=click_id,
        user=user,
    ).first()
    if click is None:
        raise StateConflict('This click session is unavailable.')
    record, replayed = claim_idempotency(
        scope=f'ptc:click:complete:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({'click_id': str(click.pk), 'claim_token': claim_token}),
        actor=user,
    )
    if replayed:
        return record.result_body, record.result_status
    if click.status != PTCClick.Status.STARTED:
        raise StateConflict('This click session cannot be completed.')
    if not hmac.compare_digest(click.claim_token_hash, _token_hash(str(claim_token))):
        raise ValidationError({'claim_token': 'The click claim token is invalid.'})
    now = timezone.now()
    ad = Advertisement.objects.select_for_update(of=('self',)).select_related('funding_journal').get(
        pk=click.advertisement_id,
    )
    expires_at = click.expires_at or click.started_at + timedelta(
        seconds=ad.duration_seconds + CLICK_EXPIRY_GRACE_SECONDS,
    )
    if now >= expires_at:
        click.status = PTCClick.Status.EXPIRED
        click.save(update_fields=['status'])
        _release_unspent_campaign_budget(ad=ad, actor=user, now=now)
        return None
    elapsed = (now - click.started_at).total_seconds()
    if elapsed < ad.duration_seconds:
        raise StateConflict('The required viewing duration has not elapsed.')
    _enforce_daily_plan_limit(user=user, now=now)
    if PTCClick.objects.filter(
        user=user,
        advertisement=ad,
        status=PTCClick.Status.COMPLETED,
    ).exclude(pk=click.pk).exists():
        raise StateConflict('Each advertisement can only be rewarded once per account.')
    if ad.is_platform_campaign:
        reward = ad.reward_per_view
        charge = reward
        reward_rule = charge_rule = None
        precision = Decimal('8')
        precision_rule = None
    elif ad.reward_per_view is not None:
        reward = charge = ad.reward_per_view
        reward_rule = charge_rule = None
        precision, precision_rule = get_decimal_rule('currency.decimal_places', click.currency)
        if precision != precision.to_integral_value() or precision < 0 or precision > 8:
            raise ConfigurationUnavailable('Currency precision configuration is invalid.')
    else:
        reward, reward_rule = get_decimal_rule('ptc.click.reward', click.currency)
        charge, charge_rule = get_decimal_rule('ptc.click.advertiser_charge', click.currency)
        precision, precision_rule = get_decimal_rule('currency.decimal_places', click.currency)
        if reward <= 0 or charge <= 0:
            raise ConfigurationUnavailable('PTC click reward and advertiser charge must be positive.')
        if precision != precision.to_integral_value() or precision < 0 or precision > 8:
            raise ConfigurationUnavailable('Currency precision configuration is invalid.')
        quantum = Decimal(1).scaleb(-int(precision))
        if reward != reward.quantize(quantum) or charge != charge.quantize(quantum):
            raise ConfigurationUnavailable('PTC reward configuration exceeds currency precision.')
    spent = ad.clicks.filter(status=PTCClick.Status.COMPLETED).aggregate(
        total=Sum('advertiser_charge'),
    )['total'] or Decimal('0')
    completed_views = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
    if ad.is_platform_campaign and (
        completed_views >= ad.max_impressions or spent + reward > ad.budget
    ):
        raise StateConflict('This advertisement has reached its campaign limits.')
    if not ad.is_platform_campaign and spent + charge > ad.budget:
        raise StateConflict('Campaign budget is exhausted.')
    owner_wallet = ad.owner.wallets.filter(currency=ad.currency).first() if not ad.is_platform_campaign else None
    viewer_wallet = ensure_wallet(user, click.currency)
    if not ad.is_platform_campaign and owner_wallet is None:
        raise StateConflict('Campaign funding is unavailable.')
    referral = Referral.objects.select_related('referrer').filter(
        referred_user=user,
    ).exclude(status=Referral.Status.BLOCKED).first()
    if referral and referral.referrer.status != get_user_model().Status.ACTIVE:
        referral = None
    referrer_wallet = ensure_wallet(referral.referrer, 'USD') if referral else None
    wallets = {
        str(wallet.pk): wallet
        for wallet in (viewer_wallet, owner_wallet, referrer_wallet)
        if wallet is not None
    }
    accounts_by_wallet_id = {}
    for wallet in sorted(wallets.values(), key=lambda item: str(item.pk)):
        accounts_by_wallet_id[wallet.pk] = lock_wallet_accounts(wallet)
    viewer_accounts = accounts_by_wallet_id[viewer_wallet.pk]
    viewer_available = viewer_accounts[LedgerAccount.Type.AVAILABLE]
    if ad.is_platform_campaign:
        platform_expense = system_account(
            code=f'ptc:platform-reward:{click.currency}',
            currency=click.currency,
            account_type=LedgerAccount.Type.EXPENSE,
        )
        lines = [
            (platform_expense, LedgerEntry.Side.DEBIT, reward),
            (viewer_available, LedgerEntry.Side.CREDIT, reward),
        ]
    else:
        owner_accounts = accounts_by_wallet_id[owner_wallet.pk]
        advertiser_reserved = owner_accounts[LedgerAccount.Type.RESERVED]
        if account_balance(advertiser_reserved) < charge:
            raise StateConflict('Campaign reserve is insufficient.')
        lines = [(advertiser_reserved, LedgerEntry.Side.DEBIT, charge)]
        if charge >= reward:
            revenue = system_account(
                code=f'ptc:revenue:{ad.currency}',
                currency=ad.currency,
                account_type=LedgerAccount.Type.REVENUE,
            )
            lines.extend([
                (viewer_available, LedgerEntry.Side.CREDIT, reward),
                (revenue, LedgerEntry.Side.CREDIT, charge - reward),
            ] if charge > reward else [(viewer_available, LedgerEntry.Side.CREDIT, reward)])
        else:
            expense = system_account(
                code=f'ptc:reward-expense:{ad.currency}',
                currency=ad.currency,
                account_type=LedgerAccount.Type.EXPENSE,
            )
            lines.extend([
                (expense, LedgerEntry.Side.DEBIT, reward - charge),
                (viewer_available, LedgerEntry.Side.CREDIT, reward),
            ])
    journal = post_journal(
        journal_type='ptc_click_reward',
        source_type='ptc_click',
        source_id=click.pk,
        actor=user,
        idempotency=record,
        lines=lines,
    )
    click.status = PTCClick.Status.COMPLETED
    click.completed_at = now
    click.reward_amount = reward
    click.advertiser_charge = charge
    click.rule_snapshot = {
        'reward': str(reward),
        'reward_rule_version': reward_rule.version if reward_rule else None,
        'advertiser_charge': str(charge),
        'advertiser_charge_rule_version': charge_rule.version if charge_rule else None,
        'currency_precision': int(precision),
        'currency_precision_rule_version': precision_rule.version if precision_rule else None,
        'platform_campaign': ad.is_platform_campaign,
    }
    click.ledger_journal = journal
    click.save(update_fields=[
        'status',
        'completed_at',
        'reward_amount',
        'advertiser_charge',
        'rule_snapshot',
        'ledger_journal',
    ])
    referral_journal = None
    if referral:
        referrer_accounts = accounts_by_wallet_id[referrer_wallet.pk]
        referral_expense = system_account(
            code='referral:ptc-expense:USD',
            currency='USD',
            account_type=LedgerAccount.Type.EXPENSE,
        )
        referral_journal = post_journal(
            journal_type='referral_ptc_commission',
            source_type='ptc_referral_click',
            source_id=click.pk,
            actor=user,
            lines=[
                (referral_expense, LedgerEntry.Side.DEBIT, REFERRAL_PTC_REWARD),
                (referrer_accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, REFERRAL_PTC_REWARD),
            ],
        )
        click.referral_journal = referral_journal
        click.save(update_fields=['referral_journal'])
    next_charge = ad.reward_per_view or charge
    campaign_exhausted = (
        (ad.max_impressions is not None and completed_views + 1 >= ad.max_impressions)
        or spent + charge >= ad.budget
        or spent + charge + next_charge > ad.budget
    )
    campaign_expired = ad.ends_at is not None and ad.ends_at <= now
    if campaign_expired or (
        ad.status == Advertisement.Status.ACTIVE and campaign_exhausted
    ):
        ad.status = Advertisement.Status.ENDED
        ad.save(update_fields=['status', 'updated_at'])
    if ad.status == Advertisement.Status.ENDED:
        _release_unspent_campaign_budget(ad=ad, actor=user, now=now)
    body = {
        'id': str(click.pk),
        'status': click.status,
        'reward_amount': str(reward),
        'currency': click.currency,
        'journal_id': str(journal.pk),
        'referral_commission': str(REFERRAL_PTC_REWARD) if referral_journal else None,
    }
    complete_idempotency(record, status_code=200, body=body)
    record_event(
        action='ptc.click.rewarded',
        actor=user,
        resource=click,
        request=request,
        metadata={
            'reward': str(reward),
            'advertiser_charge': str(charge),
            'currency': click.currency,
            'journal_id': str(journal.pk),
            'referral_journal_id': str(referral_journal.pk) if referral_journal else None,
        },
    )
    return body, 200


@transaction.atomic
def transition_advertisement(*, ad_id, actor, action, owner_id=None):
    now = timezone.now()
    _expire_stale_clicks(advertisement_id=ad_id, now=now, actor=actor)
    ad = Advertisement.objects.select_for_update(of=('self',)).select_related('funding_journal').filter(pk=ad_id).first()
    if ad is None or (
        (owner_id is not None and (ad.owner_id != owner_id or ad.is_platform_campaign))
        or (owner_id is None and not ad.is_platform_campaign)
    ):
        raise Http404
    if action not in {'pause', 'activate'}:
        raise ValidationError({'action': 'Choose pause or activate.'})
    if action == 'pause':
        if ad.status != Advertisement.Status.ACTIVE:
            raise StateConflict('Only active advertisements can be paused.')
        ad.status = Advertisement.Status.PAUSED
        ad.save(update_fields=['status', 'updated_at'])
        return ad

    if ad.status != Advertisement.Status.PAUSED or not ad.approved_by_id:
        raise StateConflict('Only approved, paused advertisements can be activated.')
    if not ad.is_platform_campaign and (
        ad.funding_journal_id is None
        or ad.funding_journal.state != LedgerJournal.State.POSTED
    ):
        raise StateConflict('A verified campaign funding journal is required before activation.')
    completed_views = ad.clicks.filter(status=PTCClick.Status.COMPLETED).count()
    spent = ad.clicks.filter(status=PTCClick.Status.COMPLETED).aggregate(
        total=Sum('advertiser_charge'),
    )['total'] or Decimal('0')
    next_charge = ad.reward_per_view
    if next_charge is None:
        next_charge, _ = get_decimal_rule('ptc.click.advertiser_charge', ad.currency)
    exhausted = (
        (ad.max_impressions is not None and completed_views >= ad.max_impressions)
        or spent >= ad.budget
        or spent + next_charge > ad.budget
        or (ad.ends_at is not None and ad.ends_at <= now)
    )
    if exhausted:
        ad.status = Advertisement.Status.ENDED
        ad.save(update_fields=['status', 'updated_at'])
        _release_unspent_campaign_budget(ad=ad, actor=actor, now=now)
        return ad
    ad.status = Advertisement.Status.ACTIVE
    ad.save(update_fields=['status', 'updated_at'])
    return ad


@transaction.atomic
def review_advertisement(*, ad_id, reviewer, approved, reason='', request=None):
    ad = Advertisement.objects.select_for_update(of=('self',)).select_related('funding_journal').get(pk=ad_id)
    if ad.is_platform_campaign:
        raise StateConflict('Platform campaigns do not use customer advertisement review.')
    if ad.status != Advertisement.Status.PENDING:
        raise StateConflict('Only pending advertisements can be reviewed.')
    if approved:
        if (
            ad.funding_journal_id is None
            or ad.funding_journal.state != LedgerJournal.State.POSTED
        ):
            raise StateConflict('A funded campaign is required before approval.')
        wallet = ad.owner.wallets.filter(currency=ad.currency).first()
        if wallet is None:
            raise StateConflict('The advertiser wallet is unavailable.')
        accounts = lock_wallet_accounts(wallet)
        if account_balance(accounts[LedgerAccount.Type.RESERVED]) < ad.budget:
            raise StateConflict('The full campaign budget is not reserved.')
        ad.status = Advertisement.Status.ACTIVE
        ad.approved_by = reviewer
        ad.starts_at = timezone.now()
        ad.save(update_fields=['status', 'approved_by', 'starts_at', 'updated_at'])
    else:
        reason = str(reason).strip()
        if not reason:
            raise ValidationError({'reason': 'A rejection reason is required.'})
        if len(reason) > 500:
            raise ValidationError({'reason': 'Rejection reasons may not exceed 500 characters.'})
        wallet = ad.owner.wallets.filter(currency=ad.currency).first()
        if wallet is None:
            raise StateConflict('The advertiser wallet is unavailable.')
        accounts = lock_wallet_accounts(wallet)
        reserved = accounts[LedgerAccount.Type.RESERVED]
        if (
            ad.funding_journal_id is None
            or ad.funding_journal.state != LedgerJournal.State.POSTED
            or _journal_movement(journal=ad.funding_journal, account=reserved) != ad.budget
        ):
            raise StateConflict('The campaign funding journal does not match the reserved budget.')
        if account_balance(reserved) < ad.budget:
            raise StateConflict('The campaign reserve is insufficient; no refund was issued.')
        ad.status = Advertisement.Status.REJECTED
        ad.rule_snapshot = {**ad.rule_snapshot, 'rejection_reason': reason}
        ad.save(update_fields=['status', 'rule_snapshot', 'updated_at'])
        journal = post_journal(
            journal_type='ptc_ad_budget_release',
            source_type='ptc_advertisement',
            source_id=ad.pk,
            actor=reviewer,
            lines=[
                (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, ad.budget),
                (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, ad.budget),
            ],
        )
        ad.rule_snapshot = {**ad.rule_snapshot, 'release_journal': str(journal.pk)}
        ad.save(update_fields=['rule_snapshot', 'updated_at'])
    return ad
