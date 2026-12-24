import re
from datetime import timedelta
from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_05UP,
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
)

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.audit.services import record_event
from apps.business_rules.services import get_decimal_rule, get_rule
from apps.common.crypto import encrypt_sensitive_value
from apps.common.exceptions import ConfigurationUnavailable, InsufficientFunds, StateConflict
from apps.notifications.services import create_notification
from apps.deposits.services import crypto_spot_price_usd
from apps.plans.models import PlanSubscription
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
from apps.withdrawals.models import WithdrawalRequest, WithdrawalSettlementEvidence

WITHDRAWAL_METHODS = [
    {'code': 'paypal', 'label': 'PayPal', 'asset': 'USD', 'network': 'paypal', 'destination_label': 'PayPal email'},
    {'code': 'visa', 'label': 'Visa', 'asset': 'USD', 'network': 'visa', 'destination_label': 'Visa payout provider reference (no card number)'},
    {'code': 'btc', 'label': 'Bitcoin', 'asset': 'BTC', 'network': 'bitcoin', 'destination_label': 'Bitcoin address'},
    {'code': 'usdt-trc20', 'label': 'USDT · TRC20', 'asset': 'USDT', 'network': 'tron', 'destination_label': 'TRC20 wallet address'},
    {'code': 'usdt-erc20', 'label': 'USDT · ERC20', 'asset': 'USDT', 'network': 'ethereum', 'destination_label': 'ERC20 wallet address'},
    {'code': 'usdc-erc20', 'label': 'USDC · ERC20', 'asset': 'USDC', 'network': 'ethereum', 'destination_label': 'ERC20 wallet address'},
    {'code': 'usdc-polygon', 'label': 'USDC · Polygon', 'asset': 'USDC', 'network': 'polygon', 'destination_label': 'Polygon wallet address'},
    {'code': 'gram-ton', 'label': 'GRAM · TON', 'asset': 'GRAM', 'network': 'ton', 'destination_label': 'TON wallet address'},
]
WITHDRAWAL_METHOD_BY_CODE = {method['code']: method for method in WITHDRAWAL_METHODS}
WITHDRAWAL_ASSET_PRECISION = {'BTC': 8, 'USDT': 6, 'USDC': 6, 'GRAM': 8}
WITHDRAWAL_MINIMUM_USD = Decimal('100')
WITHDRAWAL_PLAN_WAIT = timedelta(days=20)


def _decimal(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({'amount': 'Enter a valid decimal amount.'})
    if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -9 or amount >= Decimal('1000000000000'):
        raise ValidationError({'amount': 'Amount must be positive with no more than 9 decimal places.'})
    return amount


def _withdrawal_terms(currency, amount, *, enforce_limits=True):
    minimum, minimum_rule = get_decimal_rule('withdrawal.minimum', currency)
    maximum, maximum_rule = get_decimal_rule('withdrawal.maximum', currency)
    fixed_fee, fixed_fee_rule = get_decimal_rule('withdrawal.fee.fixed', currency)
    percent_fee, percent_fee_rule = get_decimal_rule('withdrawal.fee.percentage', currency)
    precision, precision_rule = get_decimal_rule('currency.decimal_places', currency)
    rounding_rule = get_rule('currency.rounding_mode', currency)
    rounding_name = rounding_rule.value.get('value') if isinstance(rounding_rule.value, dict) else rounding_rule.value
    rounding_modes = {
        'ROUND_05UP': ROUND_05UP,
        'ROUND_CEILING': ROUND_CEILING,
        'ROUND_DOWN': ROUND_DOWN,
        'ROUND_FLOOR': ROUND_FLOOR,
        'ROUND_HALF_DOWN': ROUND_HALF_DOWN,
        'ROUND_HALF_EVEN': ROUND_HALF_EVEN,
        'ROUND_HALF_UP': ROUND_HALF_UP,
        'ROUND_UP': ROUND_UP,
    }
    if rounding_name not in rounding_modes:
        raise ValidationError('The configured currency rounding mode is invalid.')
    if precision != precision.to_integral_value() or precision < 0 or precision > 9:
        raise ValidationError('The configured currency precision is invalid.')
    usd_minimum_rate = None
    if currency == 'USD':
        minimum = max(minimum, WITHDRAWAL_MINIMUM_USD)
    elif currency in {'BTC', 'TON'}:
        rate_asset = 'GRAM' if currency == 'TON' else currency
        usd_minimum_rate = crypto_spot_price_usd(rate_asset)
        usd_minimum_amount = (WITHDRAWAL_MINIMUM_USD / usd_minimum_rate).quantize(
            Decimal(1).scaleb(-int(precision)),
            rounding=ROUND_CEILING,
        )
        minimum = max(minimum, usd_minimum_amount)
    if amount != amount.quantize(Decimal(1).scaleb(-int(precision))):
        raise ValidationError({'amount': f'Amount supports at most {int(precision)} decimal places.'})
    if enforce_limits and amount < minimum:
        raise ValidationError({'amount': f'The minimum withdrawal is {format(minimum, "f")} {currency}.'})
    if enforce_limits and amount > maximum:
        raise ValidationError({'amount': f'Amount must be between {minimum} and {maximum} {currency}.'})
    fee = (fixed_fee + amount * percent_fee / Decimal('100')).quantize(
        Decimal(1).scaleb(-int(precision)),
        rounding=rounding_modes[rounding_name],
    )
    if fixed_fee < 0 or percent_fee < 0 or percent_fee > 100:
        raise ConfigurationUnavailable('The configured withdrawal fees are invalid.')
    if fee >= amount:
        raise ValidationError({'amount': 'The configured withdrawal fee must be less than the requested amount.'})
    return {
        'minimum': minimum,
        'minimum_rule': minimum_rule,
        'maximum': maximum,
        'maximum_rule': maximum_rule,
        'fixed_fee': fixed_fee,
        'fixed_fee_rule': fixed_fee_rule,
        'percent_fee': percent_fee,
        'percent_fee_rule': percent_fee_rule,
        'precision': int(precision),
        'precision_rule': precision_rule,
        'rounding_name': rounding_name,
        'rounding_rule': rounding_rule,
        'fee': fee,
        'net': amount - fee,
        'usd_minimum_rate': usd_minimum_rate,
    }


def _payout_quote(*, method, amount, fee, net):
    asset = method['asset']
    if asset == 'USD':
        rate = Decimal('1')
    else:
        rate = crypto_spot_price_usd(asset)
    precision = WITHDRAWAL_ASSET_PRECISION.get(asset, 2)
    payout_amount = (net / rate).quantize(
        Decimal(1).scaleb(-precision),
        rounding=ROUND_DOWN,
    )
    if payout_amount <= 0:
        raise ValidationError({'amount': 'The net amount is too small to pay out in the selected asset.'})
    return {
        'method': method['code'],
        'currency': 'USD',
        'amount': format(amount, 'f'),
        'fee_amount': format(fee, 'f'),
        'net_amount': format(net, 'f'),
        'payout_currency': asset,
        'payout_amount': format(payout_amount, 'f'),
        'exchange_rate': format(rate, 'f'),
        'units_per_usd': format(
            (Decimal('1') / rate).quantize(Decimal('0.00000001'), rounding=ROUND_DOWN),
            'f',
        ),
        'network': method['network'],
        'destination_label': method['destination_label'],
    }


def quote_withdrawal(*, method_code, amount):
    method = WITHDRAWAL_METHOD_BY_CODE.get(str(method_code).strip().lower())
    if method is None:
        raise ValidationError({'method': 'Choose a supported withdrawal method.'})
    amount = _decimal(amount)
    terms = _withdrawal_terms('USD', amount, enforce_limits=False)
    return _payout_quote(
        method=method,
        amount=amount,
        fee=terms['fee'],
        net=terms['net'],
    ) | {
        'minimum': format(terms['minimum'], 'f'),
        'maximum': format(terms['maximum'], 'f'),
    }


def _treasury_accounts(currency, network, *, lock=False):
    available = system_account(
        code=f'withdrawal:treasury:available:{currency}:{network}',
        currency=currency,
        account_type=LedgerAccount.Type.ASSET,
    )
    reserved = system_account(
        code=f'withdrawal:treasury:reserved:{currency}:{network}',
        currency=currency,
        account_type=LedgerAccount.Type.ASSET,
    )
    if not lock:
        return available, reserved
    accounts = LedgerAccount.objects.select_for_update().filter(
        pk__in=[available.pk, reserved.pk],
    ).order_by('code')
    locked_by_id = {account.pk: account for account in accounts}
    return locked_by_id[available.pk], locked_by_id[reserved.pk]


def _withdrawal_treasury_network(withdrawal):
    if withdrawal.network in WITHDRAWAL_METHOD_BY_CODE:
        return settings.WITHDRAWAL_NETWORKS.get('USD')
    return withdrawal.network


def _is_admin_manual(withdrawal):
    return withdrawal.fee_rule_snapshot.get('admin_manual') is True


def _validate_payout_destination(*, method_code, currency, destination):
    if method_code == 'paypal':
        try:
            validate_email(destination)
        except ValidationError as error:
            raise ValidationError({'payout_destination': 'Enter a valid PayPal email address.'}) from error
        return

    if method_code == 'visa':
        digits_only_destination = re.fullmatch(r'[\d\s-]+', destination)
        if digits_only_destination and 13 <= sum(character.isdigit() for character in destination) <= 19:
            raise ValidationError({'payout_destination': 'Do not enter a payment card number. Use a provider-issued payout reference.'})
        return

    patterns = {
        'btc': (r'(?i)bc1[ac-hj-np-z02-9]{11,71}', r'[13][a-km-zA-HJ-NP-Z1-9]{25,34}'),
        'usdt-trc20': (r'T[a-km-zA-HJ-NP-Z1-9]{33}',),
        'usdt-erc20': (r'0x[0-9a-fA-F]{40}',),
        'usdc-erc20': (r'0x[0-9a-fA-F]{40}',),
        'usdc-polygon': (r'0x[0-9a-fA-F]{40}',),
        'gram-ton': (r'(?:EQ|UQ|kQ|0Q)[A-Za-z0-9_-]{46}', r'(?:-1|0):[0-9a-fA-F]{64}'),
    }
    if method_code in patterns:
        if not any(re.fullmatch(pattern, destination) for pattern in patterns[method_code]):
            raise ValidationError({'payout_destination': 'Enter a valid destination address for the selected network.'})
        return

    legacy_patterns = {
        'BTC': patterns['btc'],
        'TON': patterns['gram-ton'],
    }
    if currency in legacy_patterns and not any(
        re.fullmatch(pattern, destination)
        for pattern in legacy_patterns[currency]
    ):
        raise ValidationError({'payout_destination': f'Enter a valid {currency} destination address.'})


def _validate_plan_wait(user, first_plan_purchase_at):
    if first_plan_purchase_at is None:
        raise StateConflict('Buy at least one plan before requesting a withdrawal.')

    wait_days = (
        user.withdrawal_wait_days_override
        if user.withdrawal_wait_days_override is not None
        else WITHDRAWAL_PLAN_WAIT.days
    )
    if timezone.now() < first_plan_purchase_at + timedelta(days=wait_days):
        raise StateConflict(
            f'Withdrawals become available {wait_days} full days after your first successful plan purchase.'
        )


def _validate_withdrawal_plan_eligibility(user):
    if user.withdrawal_restriction_exempt:
        return

    first_plan_purchase_at = PlanSubscription.objects.filter(
        user=user,
        ledger_journal__state=LedgerJournal.State.POSTED,
        ledger_journal__journal_type='plan_subscription',
        ledger_journal__source_type='plan',
        ledger_journal__posted_at__isnull=False,
    ).order_by('ledger_journal__posted_at').values_list(
        'ledger_journal__posted_at',
        flat=True,
    ).first()
    _validate_plan_wait(user, first_plan_purchase_at)


@transaction.atomic
def create_withdrawal(*, user, payload, idempotency_key, request=None):
    if not user.email_verified:
        raise PermissionDenied('Verify your email address before requesting a withdrawal.')

    method_code = str(payload.get('method', '')).strip().lower()
    method = WITHDRAWAL_METHOD_BY_CODE.get(method_code) if method_code else None
    if method_code and method is None:
        raise ValidationError({'method': 'Choose a supported withdrawal method.'})
    if method:
        currency = 'USD'
        network = method['code']
        treasury_network = settings.WITHDRAWAL_NETWORKS.get('USD')
        if not treasury_network:
            raise ConfigurationUnavailable('USD payout treasury is not configured.')
        payout_currency = method['asset']
    else:
        currency = str(payload.get('currency', '')).upper()
        if currency not in {'USD', 'BTC', 'TON'}:
            raise ValidationError({'currency': 'Choose USD, BTC, or TON.'})
        network = settings.WITHDRAWAL_NETWORKS.get(currency)
        if not network:
            raise ConfigurationUnavailable(f'{currency} withdrawals are not configured.')
        treasury_network = network
        payout_currency = currency
    amount = _decimal(payload.get('amount'))
    destination = str(payload.get('payout_destination', '')).strip()
    if not destination or len(destination) > 500:
        raise ValidationError({'payout_destination': 'A valid payout destination is required.'})
    _validate_payout_destination(
        method_code=method_code,
        currency=currency,
        destination=destination,
    )
    record, replayed = claim_idempotency(
        scope=f'withdrawal:create:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({
            'amount': str(amount),
            'currency': currency,
            'network': network,
            'method': method_code or currency,
            'payout_destination': destination,
        }),
        actor=user,
    )
    if replayed:
        return record.result_body, record.result_status

    wallet = ensure_wallet(user, currency)
    accounts = lock_wallet_accounts(wallet)
    available = accounts[LedgerAccount.Type.AVAILABLE]
    reserved = accounts[LedgerAccount.Type.RESERVED]
    available_balance = account_balance(available)
    if available_balance <= 0:
        raise InsufficientFunds('Your available balance is empty. Add funds before requesting a withdrawal.')
    if available_balance < amount:
        raise InsufficientFunds('Your available balance is lower than the amount requested. Reduce the amount or add funds.')

    _validate_withdrawal_plan_eligibility(user)

    terms = _withdrawal_terms(currency, amount)
    fee = terms['fee']
    net = terms['net']
    payout_amount = net
    exchange_rate = Decimal('1')
    if method:
        quote = _payout_quote(method=method, amount=amount, fee=fee, net=net)
        payout_amount = Decimal(quote['payout_amount'])
        exchange_rate = Decimal(quote['exchange_rate'])
    treasury_available, treasury_reserved = _treasury_accounts(currency, treasury_network, lock=True)
    if account_balance(treasury_available) < net:
        raise StateConflict(
            f'The {currency} payout treasury does not currently have enough available funds to fulfill this request.'
        )
    withdrawal = WithdrawalRequest.objects.create(
        user=user,
        amount=amount,
        fee_amount=fee,
        net_amount=net,
        currency=currency,
        network=network,
        payout_currency=payout_currency,
        payout_amount=payout_amount,
        idempotency=record,
        payout_destination_encrypted=encrypt_sensitive_value(destination),
        fee_rule_snapshot={
            'minimum': str(terms['minimum']),
            'minimum_version': terms['minimum_rule'].version,
            'maximum': str(terms['maximum']),
            'maximum_version': terms['maximum_rule'].version,
            'fixed_fee': str(terms['fixed_fee']),
            'fixed_fee_version': terms['fixed_fee_rule'].version,
            'percentage_fee': str(terms['percent_fee']),
            'percentage_fee_version': terms['percent_fee_rule'].version,
            'precision': terms['precision'],
            'precision_version': terms['precision_rule'].version,
            'rounding_mode': terms['rounding_name'],
            'rounding_mode_version': terms['rounding_rule'].version,
            'method': method_code or currency,
            'payout_currency': payout_currency,
            'payout_amount': str(payout_amount),
            'exchange_rate_usd': str(exchange_rate),
            'minimum_usd_rate': str(terms['usd_minimum_rate']) if terms['usd_minimum_rate'] else None,
        },
    )
    reservation = post_journal(
        journal_type='withdrawal_reservation',
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=user,
        idempotency=record,
        lines=[
            (available, LedgerEntry.Side.DEBIT, amount),
            (reserved, LedgerEntry.Side.CREDIT, amount),
        ],
    )
    treasury_reservation = post_journal(
        journal_type='withdrawal_treasury_reservation',
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=user,
        idempotency=record,
        lines=[
            (treasury_available, LedgerEntry.Side.CREDIT, net),
            (treasury_reserved, LedgerEntry.Side.DEBIT, net),
        ],
    )
    withdrawal.reservation_journal = reservation
    withdrawal.treasury_reservation_journal = treasury_reservation
    withdrawal.save(update_fields=['reservation_journal', 'treasury_reservation_journal'])
    body = {
        'id': str(withdrawal.pk),
        'amount': str(amount),
        'fee_amount': str(fee),
        'net_amount': str(net),
        'currency': currency,
        'network': network,
        'payout_currency': payout_currency,
        'payout_amount': str(payout_amount),
        'exchange_rate': str(exchange_rate),
        'status': withdrawal.status,
    }
    complete_idempotency(record, status_code=201, body=body)
    record_event(action='withdrawal.requested', actor=user, resource=withdrawal, request=request, metadata={'amount': str(amount), 'currency': currency})
    transaction.on_commit(lambda: create_notification(
        user=user,
        code='withdrawal.submitted',
        title='Withdrawal submitted',
        message='Your withdrawal request was submitted for review.',
        event_key=f'withdrawal:{withdrawal.pk}:submitted',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return body, 201


@transaction.atomic
def reject_withdrawal(*, withdrawal_id, reviewer, reason, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().select_related('user').get(pk=withdrawal_id)
    if withdrawal.status not in {WithdrawalRequest.Status.PENDING, WithdrawalRequest.Status.APPROVED}:
        raise StateConflict('Only pending or approved withdrawal requests can be rejected.')
    reason = str(reason).strip()
    if not reason or len(reason) > 500:
        raise ValidationError({'reason': 'A rejection reason of 1-500 characters is required.'})
    wallet = withdrawal.user.wallets.get(currency=withdrawal.currency)
    accounts = lock_wallet_accounts(wallet)
    if _is_admin_manual(withdrawal):
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
        ]
        metadata = {'admin_operation': 'withdrawal', 'admin_manual': True, 'withdrawal_status': 'rejected'}
        journal_type = 'admin_withdrawal_release'
    else:
        if not withdrawal.treasury_reservation_journal_id:
            raise StateConflict('The payout treasury reservation is missing; this request cannot be safely released.')
        treasury_available, treasury_reserved = _treasury_accounts(
            withdrawal.currency,
            _withdrawal_treasury_network(withdrawal),
            lock=True,
        )
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
            (treasury_reserved, LedgerEntry.Side.CREDIT, withdrawal.net_amount),
            (treasury_available, LedgerEntry.Side.DEBIT, withdrawal.net_amount),
        ]
        metadata = None
        journal_type = 'withdrawal_release'
    journal = post_journal(
        journal_type=journal_type,
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=reviewer,
        metadata=metadata,
        lines=lines,
    )
    withdrawal.status = WithdrawalRequest.Status.REJECTED
    withdrawal.rejection_reason = reason
    withdrawal.reviewer = reviewer
    withdrawal.reviewed_at = timezone.now()
    withdrawal.settlement_journal = journal
    withdrawal.save(update_fields=['status', 'rejection_reason', 'reviewer', 'reviewed_at', 'settlement_journal'])
    record_event(
        action='withdrawal.rejected',
        actor=reviewer,
        resource=withdrawal,
        request=request,
        metadata={'reason': reason, 'reservation_journal': str(withdrawal.reservation_journal_id)},
    )
    transaction.on_commit(lambda: create_notification(
        user=withdrawal.user,
        code='withdrawal.rejected',
        title='Withdrawal rejected',
        message='Your withdrawal request was rejected and reserved funds were released.',
        event_key=f'withdrawal:{withdrawal.pk}:rejected',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return withdrawal


@transaction.atomic
def approve_withdrawal(*, withdrawal_id, reviewer, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal_id)
    if withdrawal.status != WithdrawalRequest.Status.PENDING:
        raise StateConflict('Only pending withdrawal requests can be approved.')
    withdrawal.status = WithdrawalRequest.Status.APPROVED
    withdrawal.reviewer = reviewer
    withdrawal.reviewed_at = timezone.now()
    withdrawal.save(update_fields=['status', 'reviewer', 'reviewed_at'])
    record_event(action='withdrawal.approved', actor=reviewer, resource=withdrawal, request=request)
    transaction.on_commit(lambda: create_notification(
        user=withdrawal.user,
        code='withdrawal.approved',
        title='Withdrawal approved',
        message='Your withdrawal request was approved for settlement.',
        event_key=f'withdrawal:{withdrawal.pk}:approved',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return withdrawal


@transaction.atomic
def mark_withdrawal_processing(*, withdrawal_id, reviewer, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal_id)
    if withdrawal.status != WithdrawalRequest.Status.APPROVED:
        raise StateConflict('Only approved withdrawal requests can enter processing.')
    withdrawal.status = WithdrawalRequest.Status.PROCESSING
    withdrawal.reviewer = reviewer
    withdrawal.save(update_fields=['status', 'reviewer'])
    record_event(action='withdrawal.processing', actor=reviewer, resource=withdrawal, request=request)
    transaction.on_commit(lambda: create_notification(
        user=withdrawal.user,
        code='withdrawal.processing',
        title='Withdrawal processing',
        message='Your withdrawal is being processed by the payout operator.',
        event_key=f'withdrawal:{withdrawal.pk}:processing',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return withdrawal


@transaction.atomic
def mark_withdrawal_failed(*, withdrawal_id, reviewer, reason, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().select_related('user').get(pk=withdrawal_id)
    if withdrawal.status not in {WithdrawalRequest.Status.APPROVED, WithdrawalRequest.Status.PROCESSING}:
        raise StateConflict('Only approved or processing withdrawals can be marked failed.')
    reason = str(reason).strip()
    if not reason or len(reason) > 500:
        raise ValidationError({'reason': 'A failure reason of 1-500 characters is required.'})
    wallet = withdrawal.user.wallets.get(currency=withdrawal.currency)
    accounts = lock_wallet_accounts(wallet)
    if _is_admin_manual(withdrawal):
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
        ]
        metadata = {'admin_operation': 'withdrawal', 'admin_manual': True, 'withdrawal_status': 'failed'}
        journal_type = 'admin_withdrawal_release'
    else:
        treasury_available, treasury_reserved = _treasury_accounts(
            withdrawal.currency,
            _withdrawal_treasury_network(withdrawal),
            lock=True,
        )
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
            (treasury_reserved, LedgerEntry.Side.CREDIT, withdrawal.net_amount),
            (treasury_available, LedgerEntry.Side.DEBIT, withdrawal.net_amount),
        ]
        metadata = None
        journal_type = 'withdrawal_release'
    journal = post_journal(
        journal_type=journal_type,
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=reviewer,
        metadata=metadata,
        lines=lines,
    )
    withdrawal.status = WithdrawalRequest.Status.FAILED
    withdrawal.rejection_reason = reason
    withdrawal.reviewer = reviewer
    withdrawal.reviewed_at = timezone.now()
    withdrawal.settlement_journal = journal
    withdrawal.save(update_fields=['status', 'rejection_reason', 'reviewer', 'reviewed_at', 'settlement_journal'])
    record_event(
        action='withdrawal.failed',
        actor=reviewer,
        resource=withdrawal,
        request=request,
        metadata={'reason': reason, 'reservation_journal': str(withdrawal.reservation_journal_id)},
    )
    transaction.on_commit(lambda: create_notification(
        user=withdrawal.user,
        code='withdrawal.failed',
        title='Withdrawal failed',
        message='Your withdrawal failed and reserved funds were released.',
        event_key=f'withdrawal:{withdrawal.pk}:failed',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return withdrawal


@transaction.atomic
def cancel_withdrawal(*, withdrawal_id, user, idempotency_key, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().filter(
        pk=withdrawal_id,
        user=user,
    ).first()
    if withdrawal is None:
        raise Http404
    record, replayed = claim_idempotency(
        scope=f'withdrawal:cancel:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({'withdrawal_id': str(withdrawal.pk)}),
        actor=user,
    )
    if replayed:
        return record.result_body, record.result_status
    if withdrawal.status != WithdrawalRequest.Status.PENDING:
        raise StateConflict('Only pending withdrawal requests can be cancelled.')
    wallet = withdrawal.user.wallets.get(currency=withdrawal.currency)
    accounts = lock_wallet_accounts(wallet)
    if _is_admin_manual(withdrawal):
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
        ]
        metadata = {'admin_operation': 'withdrawal', 'admin_manual': True, 'withdrawal_status': 'cancelled'}
        journal_type = 'admin_withdrawal_release'
    else:
        if not withdrawal.treasury_reservation_journal_id:
            raise StateConflict('The payout treasury reservation is missing; this request cannot be safely cancelled.')
        treasury_available, treasury_reserved = _treasury_accounts(
            withdrawal.currency,
            _withdrawal_treasury_network(withdrawal),
            lock=True,
        )
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, withdrawal.amount),
            (treasury_reserved, LedgerEntry.Side.CREDIT, withdrawal.net_amount),
            (treasury_available, LedgerEntry.Side.DEBIT, withdrawal.net_amount),
        ]
        metadata = None
        journal_type = 'withdrawal_release'
    journal = post_journal(
        journal_type=journal_type,
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=user,
        idempotency=record,
        metadata=metadata,
        lines=lines,
    )
    withdrawal.status = WithdrawalRequest.Status.CANCELLED
    withdrawal.settlement_journal = journal
    withdrawal.save(update_fields=['status', 'settlement_journal'])
    body = {
        'id': str(withdrawal.pk),
        'status': withdrawal.status,
        'journal_id': str(journal.pk),
    }
    complete_idempotency(record, status_code=200, body=body)
    record_event(action='withdrawal.cancelled', actor=user, resource=withdrawal, request=request)
    transaction.on_commit(lambda: create_notification(
        user=user,
        code='withdrawal.cancelled',
        title='Withdrawal cancelled',
        message='Your withdrawal was cancelled and reserved funds were released.',
        event_key=f'withdrawal:{withdrawal.pk}:cancelled',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return body, 200


@transaction.atomic
def mark_withdrawal_paid(*, withdrawal_id, reviewer, evidence, request=None):
    withdrawal = WithdrawalRequest.objects.select_for_update().select_related('user').get(pk=withdrawal_id)
    if withdrawal.status not in {WithdrawalRequest.Status.APPROVED, WithdrawalRequest.Status.PROCESSING}:
        raise StateConflict('Only approved or processing withdrawals can be settled.')
    if not isinstance(evidence, dict):
        raise ValidationError({'evidence': 'Structured settlement evidence is required.'})
    transaction_reference = str(evidence.get('payout_reference', '')).strip()
    if not transaction_reference or len(transaction_reference) > 200:
        raise ValidationError({'transaction_reference': 'A payment transaction reference of 1-200 characters is required.'})
    if WithdrawalRequest.objects.filter(payout_reference__iexact=transaction_reference).exclude(pk=withdrawal.pk).exists():
        raise StateConflict('This payment reference is already recorded on another withdrawal.')
    if evidence.get('external_execution_confirmed') is not True:
        raise ValidationError({'external_execution_confirmed': 'You must confirm that the external payment was executed.'})
    try:
        paid_amount = Decimal(str(evidence.get('paid_amount', '')))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({'paid_amount': 'Enter the actual payout amount.'})
    expected_amount = withdrawal.payout_amount if withdrawal.payout_amount is not None else withdrawal.net_amount
    expected_currency = (withdrawal.payout_currency or withdrawal.currency).upper()
    if not paid_amount.is_finite() or paid_amount != expected_amount:
        raise ValidationError({'paid_amount': f'Paid amount must equal the approved payout amount of {expected_amount}.'})
    currency = str(evidence.get('currency', '')).strip().upper()
    if currency != expected_currency:
        raise ValidationError({'currency': f'Currency must equal the payout currency {expected_currency}.'})
    destination_mask = str(evidence.get('destination_mask', '')).strip()
    if not destination_mask or len(destination_mask) > 500:
        raise ValidationError({'destination_mask': 'Provide a masked payout destination for 1-500 characters.'})
    executed_at = parse_datetime(str(evidence.get('executed_at', '')).strip())
    if executed_at is None:
        raise ValidationError({'executed_at': 'Provide the actual external payment execution date and time.'})
    if timezone.is_naive(executed_at):
        executed_at = timezone.make_aware(executed_at, timezone.get_current_timezone())
    if executed_at > timezone.now():
        raise ValidationError({'executed_at': 'The execution date cannot be in the future.'})
    supporting_reference = str(evidence.get('supporting_reference', '')).strip()
    if not supporting_reference or len(supporting_reference) > 500:
        raise ValidationError({'supporting_reference': 'A receipt number or supporting operator evidence reference is required.'})
    wallet = withdrawal.user.wallets.get(currency=withdrawal.currency)
    accounts = lock_wallet_accounts(wallet)
    if _is_admin_manual(withdrawal):
        clearing = system_account(
            code=f'admin:withdrawal-clearing:{withdrawal.currency}',
            currency=withdrawal.currency,
            account_type=LedgerAccount.Type.ASSET,
        )
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (clearing, LedgerEntry.Side.CREDIT, withdrawal.amount),
        ]
        metadata = {
            'admin_operation': 'withdrawal',
            'admin_manual': True,
            'description': withdrawal.fee_rule_snapshot.get('reason', ''),
            'reference': transaction_reference,
            'withdrawal_status': 'paid',
            'external_payment': True,
        }
    else:
        if not withdrawal.treasury_reservation_journal_id:
            raise StateConflict('The payout treasury reservation is missing; this request cannot be settled.')
        _, treasury_reserved = _treasury_accounts(
            withdrawal.currency,
            _withdrawal_treasury_network(withdrawal),
            lock=True,
        )
        lines = [
            (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, withdrawal.amount),
            (treasury_reserved, LedgerEntry.Side.CREDIT, withdrawal.net_amount),
        ]
        metadata = None
    if withdrawal.fee_amount:
        fee_account = system_account(
            code=f'withdrawal:fee-revenue:{withdrawal.currency}',
            currency=withdrawal.currency,
            account_type=LedgerAccount.Type.REVENUE,
        )
        lines.append((fee_account, LedgerEntry.Side.CREDIT, withdrawal.fee_amount))
    journal = post_journal(
        journal_type='withdrawal_settlement',
        source_type='withdrawal_request',
        source_id=withdrawal.pk,
        actor=reviewer,
        metadata=metadata,
        lines=lines,
    )
    withdrawal.status = WithdrawalRequest.Status.PAID
    withdrawal.paid_at = timezone.now()
    withdrawal.settlement_journal = journal
    withdrawal.payout_reference = transaction_reference
    withdrawal.save(update_fields=['status', 'paid_at', 'settlement_journal', 'payout_reference'])
    WithdrawalSettlementEvidence.objects.create(
        withdrawal=withdrawal,
        payout_reference=transaction_reference,
        paid_amount=paid_amount,
        currency=currency,
        destination_mask=destination_mask,
        executed_at=executed_at,
        administrator=reviewer,
        external_execution_confirmed=True,
        supporting_reference=supporting_reference,
    )
    record_event(
        action='withdrawal.marked_paid',
        actor=reviewer,
        resource=withdrawal,
        request=request,
        metadata={
            'transaction_reference': transaction_reference,
            'paid_amount': str(paid_amount),
            'currency': currency,
            'destination_mask': destination_mask,
            'executed_at': executed_at.isoformat(),
            'manual_external_payment': True,
            'supporting_reference': supporting_reference,
        },
    )
    transaction.on_commit(lambda: create_notification(
        user=withdrawal.user,
        code='withdrawal.paid',
        title='Withdrawal settled',
        message='Your withdrawal was marked paid after documented external settlement.',
        event_key=f'withdrawal:{withdrawal.pk}:paid',
        data={'withdrawal_id': str(withdrawal.pk), 'status': withdrawal.status},
    ))
    return withdrawal
