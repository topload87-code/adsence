import json
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from typing import NoReturn
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.common.exceptions import ConfigurationUnavailable, PaymentProviderUnavailable, StateConflict
from apps.deposits.models import DepositRequest
from apps.wallet.models import LedgerAccount, LedgerEntry
from apps.wallet.services import (
    canonical_request_hash,
    claim_idempotency,
    complete_idempotency,
    ensure_wallet,
    lock_wallet_accounts,
    post_journal,
    system_account,
)

CRYPTO_PRICE_SYMBOLS = {
    'BTC': 'BTC',
    'ETH': 'ETH',
    'SOL': 'SOL',
    'USDC': 'USDC',
    'USDT': 'USDT',
}
COINGECKO_PRICE_IDS = {'GRAM': 'the-open-network'}
CRYPTO_PRICE_CACHE_SECONDS = 30
CRYPTO_QUOTE_TTL_SECONDS = 10 * 60


def _decimal(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({'amount': 'Enter a valid decimal amount.'})
    if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -8 or amount >= Decimal('1000000000000'):
        raise ValidationError({'amount': 'Amount must be positive with no more than 8 decimal places.'})
    return amount


def crypto_deposit_options():
    return _configured_crypto_deposit_options()


def _configured_crypto_deposit_options():
    options = []
    for asset, networks in settings.CRYPTO_DEPOSIT_WALLETS.items():
        for network, address in networks.items():
            options.append({
                'asset': asset.upper(),
                'network': network,
                'address': address,
                'currency': 'USD',
            })
    return options


def crypto_spot_price_usd(asset):
    coingecko_id = COINGECKO_PRICE_IDS.get(asset)
    symbol = CRYPTO_PRICE_SYMBOLS.get(asset)
    if symbol is None and coingecko_id is None:
        raise ValidationError({'asset': 'A live price is not available for this cryptocurrency.'})
    cache_key = (
        f'deposit_spot_price:coingecko:{coingecko_id}'
        if coingecko_id
        else f'deposit_spot_price:{symbol}'
    )
    cached = cache.get(cache_key)
    if cached:
        return Decimal(cached['price'])

    url = (
        f'https://api.coingecko.com/api/v3/simple/price?ids={coingecko_id}&vs_currencies=usd'
        if coingecko_id
        else f'https://api.coinbase.com/v2/prices/{symbol}-USD/spot'
    )
    request = Request(
        url,
        headers={'Accept': 'application/json', 'User-Agent': 'Adsenze/1.0'},
    )
    try:
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read())
    except (URLError, TimeoutError, OSError) as error:
        raise ConfigurationUnavailable('Live cryptocurrency pricing is temporarily unavailable. Please try again.') from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ConfigurationUnavailable('The price service returned an invalid response. Please try again.') from error

    try:
        if coingecko_id:
            price = Decimal(str(payload[coingecko_id]['usd']))
        else:
            data = payload['data']
            price = Decimal(data['amount'])
            if data['base'] != symbol or data['currency'] != 'USD':
                raise ValueError('The price service returned an invalid USD quote.')
        if not price.is_finite() or price <= 0:
            raise ValueError('The price service returned an invalid USD quote.')
    except (KeyError, TypeError, ValueError, InvalidOperation) as error:
        raise ConfigurationUnavailable('The price service returned an invalid USD quote. Please try again.') from error

    cache.set(cache_key, {'price': str(price)}, CRYPTO_PRICE_CACHE_SECONDS)
    return price


def crypto_deposit_quote(*, asset, network, amount):
    asset = str(asset).strip().upper()
    network = str(network).strip()
    if not any(
        option['asset'] == asset and option['network'] == network
        for option in _configured_crypto_deposit_options()
    ):
        raise ValidationError({'network': 'The selected cryptocurrency and network are unavailable.'})

    amount = _decimal(amount)
    if amount.as_tuple().exponent < -2:
        raise ValidationError({'amount': 'Deposit amount supports at most 2 decimal places.'})
    price = crypto_spot_price_usd(asset)
    crypto_amount = (amount / price).quantize(Decimal('0.00000001'), rounding=ROUND_CEILING)
    quoted_at = timezone.now()
    return {
        'asset': asset,
        'network': network,
        'amount_usd': format(amount.quantize(Decimal('0.01')), '.2f'),
        'price_usd': format(price, 'f'),
        'crypto_amount': format(crypto_amount, '.8f'),
        'provider': 'coingecko_simple_price' if asset in COINGECKO_PRICE_IDS else 'coinbase_spot',
        'quoted_at': quoted_at.isoformat(),
        'expires_at': (quoted_at + timedelta(seconds=CRYPTO_QUOTE_TTL_SECONDS)).isoformat(),
    }


def create_provider_checkout_attempt(*, user, provider_code, request=None) -> NoReturn:
    if provider_code not in {'paypal', 'visa'}:
        raise ValidationError({'provider_code': 'Choose a supported payment method.'})
    record_event(
        action='deposit.provider_checkout_failed',
        actor=user,
        request=request,
        outcome=AuditEvent.Outcome.FAILURE,
        metadata={
            'provider_code': provider_code,
            'reason_code': 'provider_integration_unavailable',
        },
    )
    raise PaymentProviderUnavailable()


def create_crypto_deposit(*, user, payload, idempotency_key, request=None):
    amount = _decimal(payload.get('amount'))
    if amount.as_tuple().exponent < -2:
        raise ValidationError({'amount': 'Deposit amount supports at most 2 decimal places.'})
    if str(payload.get('currency', '')).strip().upper() != 'USD':
        raise ValidationError({'currency': 'Crypto deposits are credited in USD only.'})
    asset = str(payload.get('asset', '')).strip().upper()
    network = str(payload.get('network', '')).strip()
    transaction_hash = str(payload.get('transaction_hash', '')).strip()
    if not any(
        option['asset'] == asset and option['network'] == network
        for option in crypto_deposit_options()
    ):
        raise ValidationError({'network': 'Choose a configured cryptocurrency network.'})
    if len(transaction_hash) < 16 or len(transaction_hash) > 200:
        raise ValidationError({'transaction_hash': 'Enter a transaction ID of 16-200 characters.'})

    record, replayed = claim_idempotency(
        scope=f'deposit:create:{user.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash({
            'amount': str(amount),
            'asset': asset,
            'currency': 'USD',
            'network': network,
            'transaction_hash': transaction_hash,
        }),
        actor=user,
    )
    if replayed:
        return record.result_body, record.result_status
    if DepositRequest.objects.filter(transaction_hash__iexact=transaction_hash).exists():
        raise StateConflict('This transaction ID has already been submitted.')

    option = next(
        item for item in crypto_deposit_options()
        if item['asset'] == asset and item['network'] == network
    )
    deposit = DepositRequest.objects.create(
        user=user,
        amount=amount,
        currency='USD',
        public_reference=uuid.uuid4().hex.upper(),
        asset=asset,
        network=network,
        wallet_address=option['address'],
        transaction_hash=transaction_hash,
        rule_snapshot={'verification_mode': 'manual_admin_review'},
    )
    body = {
        'id': str(deposit.pk),
        'reference': deposit.public_reference,
        'status': deposit.status,
    }
    complete_idempotency(record, status_code=201, body=body)
    record_event(
        action='deposit.crypto_submitted_for_manual_review',
        actor=user,
        resource=deposit,
        request=request,
        metadata={
            'amount': str(amount),
            'asset': asset,
            'network': network,
            'transaction_hash': transaction_hash,
        },
    )
    return body, 201


@transaction.atomic
def approve_crypto_deposit(*, deposit_id, reviewer, manual_verification_confirmed=False, request=None):
    deposit = DepositRequest.objects.select_for_update(of=('self',)).select_related(
        'provider',
        'user',
    ).get(pk=deposit_id)
    if deposit.status != DepositRequest.Status.PENDING:
        raise StateConflict('Only pending deposit requests can be approved.')
    if deposit.provider_id or not all((deposit.asset, deposit.network, deposit.wallet_address, deposit.transaction_hash)):
        raise StateConflict('Only complete cryptocurrency deposit requests can be manually approved.')
    if manual_verification_confirmed is not True:
        raise ValidationError({
            'manual_verification_confirmed': (
                'Confirm that the transaction, network, recipient, amount, and confirmations were checked on-chain.'
            ),
        })

    wallet = ensure_wallet(deposit.user, deposit.currency)
    accounts = lock_wallet_accounts(wallet)
    clearing = system_account(
        code=f'deposit:crypto-manual-clearing:{deposit.currency}',
        currency=deposit.currency,
        account_type=LedgerAccount.Type.ASSET,
    )
    journal = post_journal(
        journal_type='crypto_deposit_manual_credit',
        source_type='deposit_request',
        source_id=deposit.pk,
        actor=reviewer,
        lines=[
            (clearing, LedgerEntry.Side.DEBIT, deposit.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, deposit.amount),
        ],
    )
    reviewed_at = timezone.now()
    deposit.status = DepositRequest.Status.APPROVED
    deposit.reviewer = reviewer
    deposit.reviewed_at = reviewed_at
    deposit.settled_at = reviewed_at
    deposit.ledger_journal = journal
    deposit.rule_snapshot = {
        **deposit.rule_snapshot,
        'manual_verification': {
            'confirmed': True,
            'reviewer_id': str(reviewer.pk),
            'verified_at': reviewed_at.isoformat(),
            'transaction_hash': deposit.transaction_hash,
            'asset': deposit.asset,
            'network': deposit.network,
            'wallet_address': deposit.wallet_address,
            'credited_amount': str(deposit.amount),
            'currency': deposit.currency,
        },
    }
    deposit.save(update_fields=[
        'status',
        'reviewer',
        'reviewed_at',
        'settled_at',
        'ledger_journal',
        'rule_snapshot',
        'updated_at',
    ])
    record_event(
        action='deposit.crypto_manually_verified_and_credited',
        actor=reviewer,
        resource=deposit,
        request=request,
        metadata={
            'manual_verification_confirmed': True,
            'transaction_hash': deposit.transaction_hash,
            'asset': deposit.asset,
            'network': deposit.network,
            'amount': str(deposit.amount),
            'currency': deposit.currency,
            'ledger_journal_id': str(journal.pk),
        },
    )
    return deposit


@transaction.atomic
def reject_deposit_request(*, deposit_id, reviewer, reason, request=None):
    deposit = DepositRequest.objects.select_for_update().select_related('provider').get(pk=deposit_id)
    if deposit.status != DepositRequest.Status.PENDING:
        raise StateConflict('Only pending deposit requests can be rejected.')
    reason = str(reason).strip()
    if not reason or len(reason) > 500:
        raise ValidationError({'reason': 'A rejection reason of 1-500 characters is required.'})
    deposit.status = DepositRequest.Status.REJECTED
    deposit.rejection_reason = reason
    deposit.reviewer = reviewer
    deposit.reviewed_at = timezone.now()
    deposit.save(update_fields=['status', 'rejection_reason', 'reviewer', 'reviewed_at', 'updated_at'])
    record_event(action='deposit.rejected', actor=reviewer, resource=deposit, request=request, metadata={'reason': reason})
    return deposit


