import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record_event
from apps.common.crypto import encrypt_sensitive_value
from apps.common.exceptions import IdempotencyConflict, InsufficientFunds, StateConflict
from apps.withdrawals.models import WithdrawalRequest
from apps.wallet.models import (
    IdempotencyRecord,
    LedgerAccount,
    LedgerEntry,
    LedgerJournal,
    Wallet,
)


def canonical_request_hash(payload):
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def claim_idempotency(*, scope, key, request_hash, actor=None):
    if not key or len(key) > 128:
        raise ValidationError({'Idempotency-Key': 'A key of 1-128 characters is required.'})
    try:
        with transaction.atomic():
            record = IdempotencyRecord.objects.create(
                scope=scope,
                key=key,
                request_hash=request_hash,
                actor=actor,
            )
        return record, False
    except IntegrityError:
        record = IdempotencyRecord.objects.select_for_update().get(scope=scope, key=key)
        if record.request_hash != request_hash:
            raise IdempotencyConflict()
        if record.state != 'completed':
            raise IdempotencyConflict('The original request is still being processed.')
        return record, True


def complete_idempotency(record, *, status_code, body):
    record.state = 'completed'
    record.result_status = status_code
    record.result_body = body
    record.completed_at = timezone.now()
    record.save(update_fields=['state', 'result_status', 'result_body', 'completed_at'])
    return record


@transaction.atomic
def ensure_wallet(user, currency):
    currency = currency.upper()
    wallet, _ = Wallet.objects.get_or_create(user=user, currency=currency)
    LedgerAccount.objects.get_or_create(
        wallet=wallet,
        account_type=LedgerAccount.Type.AVAILABLE,
        currency=currency,
        defaults={'code': f'user:{wallet.pk}:{currency}:available'},
    )
    LedgerAccount.objects.get_or_create(
        wallet=wallet,
        account_type=LedgerAccount.Type.RESERVED,
        currency=currency,
        defaults={'code': f'user:{wallet.pk}:{currency}:reserved'},
    )
    return wallet


def system_account(*, code, currency, account_type):
    account, _ = LedgerAccount.objects.get_or_create(
        code=code,
        defaults={'currency': currency.upper(), 'account_type': account_type},
    )
    if account.currency != currency.upper() or account.account_type != account_type or account.wallet_id is not None:
        raise ValidationError('The configured ledger account does not match the requested account.')
    return account


def lock_wallet_accounts(wallet):
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    if wallet.status != Wallet.Status.ACTIVE:
        raise StateConflict('This wallet is not available for financial operations.')
    accounts = list(
        LedgerAccount.objects.select_for_update()
        .filter(wallet=wallet, active=True)
        .order_by('account_type')
    )
    by_type = {account.account_type: account for account in accounts}
    if LedgerAccount.Type.AVAILABLE not in by_type or LedgerAccount.Type.RESERVED not in by_type:
        raise ValidationError('The wallet ledger accounts are not configured.')
    return by_type


def account_balance(account):
    totals = account.entries.filter(journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED]).aggregate(
        debit=Sum('amount', filter=Q(side=LedgerEntry.Side.DEBIT)),
        credit=Sum('amount', filter=Q(side=LedgerEntry.Side.CREDIT)),
    )
    debit = totals['debit'] or Decimal('0')
    credit = totals['credit'] or Decimal('0')
    if account.account_type in {LedgerAccount.Type.AVAILABLE, LedgerAccount.Type.RESERVED}:
        return credit - debit
    return debit - credit


def wallet_balances(wallet, *, lock=False):
    accounts = lock_wallet_accounts(wallet) if lock else {
        account.account_type: account
        for account in wallet.ledger_accounts.filter(active=True)
    }
    if LedgerAccount.Type.AVAILABLE not in accounts or LedgerAccount.Type.RESERVED not in accounts:
        raise ValidationError('The wallet ledger accounts are not configured.')
    return {
        'available': account_balance(accounts[LedgerAccount.Type.AVAILABLE]),
        'reserved': account_balance(accounts[LedgerAccount.Type.RESERVED]),
        'currency': wallet.currency,
    }


def externally_funded_balance(wallet, *, available_account=None):
    if available_account is None:
        available_account = wallet.ledger_accounts.filter(
            account_type=LedgerAccount.Type.AVAILABLE,
            active=True,
        ).first()
    if available_account is None:
        raise ValidationError('The wallet available account is not configured.')

    movements = []
    entries = (
        LedgerEntry.objects
        .filter(
            account=available_account,
            journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED],
        )
        .select_related('journal')
        .order_by('journal__created_at', 'journal_id', 'id')
    )
    current_journal_id = None
    current_journal = None
    debit = Decimal('0')
    credit = Decimal('0')
    for entry in entries.iterator():
        if current_journal_id is not None and entry.journal_id != current_journal_id:
            movements.append((current_journal, debit, credit))
            debit = Decimal('0')
            credit = Decimal('0')
        current_journal_id = entry.journal_id
        current_journal = entry.journal
        if entry.side == LedgerEntry.Side.DEBIT:
            debit += entry.amount
        else:
            credit += entry.amount
    if current_journal_id is not None:
        movements.append((current_journal, debit, credit))

    release_journals = [
        journal for journal, _, credit_amount in movements
        if credit_amount > 0 and journal.journal_type in {
            'admin_withdrawal_release',
            'ptc_ad_budget_release',
            'withdrawal_release',
        }
    ]
    withdrawal_release_ids = {
        journal.pk for journal in release_journals
        if journal.journal_type in {'admin_withdrawal_release', 'withdrawal_release'}
    }
    withdrawal_reservations = {}
    if withdrawal_release_ids:
        from apps.withdrawals.models import WithdrawalRequest

        withdrawal_reservations = dict(
            WithdrawalRequest.objects.filter(
                user=wallet.user,
                settlement_journal_id__in=withdrawal_release_ids,
            ).values_list('settlement_journal_id', 'reservation_journal_id')
        )
    ptc_advertisement_ids = {
        journal.source_id for journal in release_journals
        if journal.journal_type == 'ptc_ad_budget_release'
    }
    ptc_reservations = {}
    if ptc_advertisement_ids:
        from apps.ptc.models import Advertisement

        ptc_reservations = {
            str(ad_id): journal_id
            for ad_id, journal_id in Advertisement.objects.filter(
                owner=wallet.user,
                currency=wallet.currency,
                pk__in=ptc_advertisement_ids,
                funding_journal__isnull=False,
            ).values_list('pk', 'funding_journal_id')
        }

    funded_debits = {}
    deposited_balance = Decimal('0')
    reward_balance = Decimal('0')
    for journal, debit_amount, credit_amount in movements:
        if debit_amount:
            if journal.journal_type == 'plan_subscription':
                deposited_spent = min(deposited_balance, debit_amount)
                reward_spent = min(reward_balance, debit_amount - deposited_spent)
            else:
                reward_spent = min(reward_balance, debit_amount)
                deposited_spent = min(deposited_balance, debit_amount - reward_spent)
            deposited_balance -= deposited_spent
            reward_balance -= reward_spent
            funded_debits[journal.pk] = {
                'deposited': deposited_spent,
                'reward': reward_spent,
            }
        if journal.journal_type == 'crypto_deposit_manual_credit':
            deposited_balance += credit_amount
            continue
        if credit_amount <= 0:
            continue
        original_journal_id = None
        if journal.journal_type in {
            'admin_withdrawal_release',
            'withdrawal_release',
        }:
            original_journal_id = withdrawal_reservations.get(journal.pk)
        if original_journal_id is None and journal.journal_type == 'ptc_ad_budget_release':
            original_journal_id = ptc_reservations.get(journal.source_id)
        if original_journal_id is None and journal.journal_type == 'reversal':
            original_journal_id = journal.reversal_of_id
        if original_journal_id is not None:
            allocation = funded_debits.get(original_journal_id)
            if allocation is not None:
                reward_restored = min(credit_amount, allocation['reward'])
                deposited_restored = min(
                    credit_amount - reward_restored,
                    allocation['deposited'],
                )
                reward_balance += reward_restored
                deposited_balance += deposited_restored
                allocation['reward'] -= reward_restored
                allocation['deposited'] -= deposited_restored
        else:
            reward_balance += credit_amount

    return max(Decimal('0'), min(deposited_balance, account_balance(available_account)))


@transaction.atomic
def create_admin_wallet_transaction(
    *,
    user,
    operation,
    amount,
    currency,
    reason='',
    reference='',
    payout_destination='',
    payout_status='pending',
    actor,
    idempotency_key,
    request=None,
):
    currency = str(currency).strip().upper()
    reason = str(reason).strip()
    reference = str(reference).strip()
    payout_destination = str(payout_destination).strip()
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({'amount': 'Enter a valid decimal amount.'})
    precision = 9 if currency == 'TON' else 8
    decimal_places = max(-amount.normalize().as_tuple().exponent, 0) if amount.is_finite() else precision + 1
    if not amount.is_finite() or amount <= 0 or decimal_places > precision or amount >= Decimal('1000000000000'):
        raise ValidationError({'amount': f'Amount must be positive with no more than {precision} decimal places.'})
    if operation not in {'deposit', 'withdrawal', 'balance_credit', 'balance_debit'}:
        raise ValidationError({'operation': 'Choose a supported wallet operation.'})
    if currency not in {'USD', *settings.WITHDRAWAL_NETWORKS.keys()}:
        raise ValidationError({'currency': 'Choose a supported wallet currency.'})
    if operation in {'balance_credit', 'balance_debit'} and not reason:
        raise ValidationError({'reason': 'A reason of 1-500 characters is required for balance adjustments.'})
    if len(reason) > 500:
        raise ValidationError({'reason': 'Reason cannot exceed 500 characters.'})
    if len(reference) > 200:
        raise ValidationError({'reference': 'Reference cannot exceed 200 characters.'})
    if len(payout_destination) > 500:
        raise ValidationError({'payout_destination': 'Destination cannot exceed 500 characters.'})
    if operation == 'withdrawal':
        if payout_status not in {'pending', 'paid'}:
            raise ValidationError({'payout_status': 'Choose pending or paid.'})
        if payout_status == 'paid' and not reference:
            raise ValidationError({'reference': 'A payment reference is required when the withdrawal is already paid.'})
        if payout_destination and currency in {'BTC', 'TON'}:
            from apps.withdrawals.services import _validate_payout_destination

            _validate_payout_destination(
                method_code='',
                currency=currency,
                destination=payout_destination,
            )
    elif payout_status != 'pending':
        raise ValidationError({'payout_status': 'Payment status only applies to withdrawals.'})

    payload = {
        'user_id': str(user.pk),
        'operation': operation,
        'amount': str(amount),
        'currency': currency,
        'reason': reason,
        'reference': reference,
        'payout_destination': payout_destination,
        'payout_status': payout_status,
    }
    record, replayed = claim_idempotency(
        scope=f'admin:wallet-transaction:{actor.pk}',
        key=idempotency_key,
        request_hash=canonical_request_hash(payload),
        actor=actor,
    )
    if replayed:
        return record.result_body, record.result_status
    if operation == 'withdrawal' and payout_status == 'paid':
        if WithdrawalRequest.objects.filter(payout_reference__iexact=reference).exists():
            raise StateConflict('This payment reference is already recorded on another withdrawal.')

    wallet = ensure_wallet(user, currency)
    accounts = lock_wallet_accounts(wallet)
    available = accounts[LedgerAccount.Type.AVAILABLE]
    current_balance = account_balance(available)
    operation_id = uuid.uuid4()
    settlement_journal = None

    if operation == 'withdrawal':
        if current_balance < amount:
            raise InsufficientFunds('The user does not have enough available balance for this withdrawal.')
        now = timezone.now()
        withdrawal = WithdrawalRequest.objects.create(
            user=user,
            amount=amount,
            fee_amount=Decimal('0'),
            net_amount=amount,
            currency=currency,
            network='admin_manual',
            payout_currency=currency,
            payout_amount=amount,
            status=(
                WithdrawalRequest.Status.PAID
                if payout_status == 'paid'
                else WithdrawalRequest.Status.PENDING
            ),
            idempotency=record,
            payout_destination_encrypted=encrypt_sensitive_value(payout_destination),
            fee_rule_snapshot={
                'admin_manual': True,
                'reason': reason,
                'reference': reference,
            },
            payout_reference=reference if payout_status == 'paid' else '',
            reviewer=actor if payout_status == 'paid' else None,
            reviewed_at=now if payout_status == 'paid' else None,
            paid_at=now if payout_status == 'paid' else None,
        )
        journal = post_journal(
            journal_type='admin_withdrawal_reservation',
            source_type='withdrawal_request',
            source_id=withdrawal.pk,
            actor=actor,
            idempotency=record,
            metadata={
                'admin_operation': 'withdrawal',
                'admin_manual': True,
                'description': reason,
                'reference': reference,
                'withdrawal_status': payout_status,
                'external_payment': payout_status == 'paid',
            },
            lines=[
                (available, LedgerEntry.Side.DEBIT, amount),
                (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.CREDIT, amount),
            ],
        )
        withdrawal.reservation_journal = journal
        withdrawal.save(update_fields=['reservation_journal'])
        if payout_status == 'paid':
            clearing = system_account(
                code=f'admin:withdrawal-clearing:{currency}',
                currency=currency,
                account_type=LedgerAccount.Type.ASSET,
            )
            settlement_journal = post_journal(
                journal_type='withdrawal_settlement',
                source_type='withdrawal_request',
                source_id=withdrawal.pk,
                actor=actor,
                idempotency=record,
                metadata={
                    'admin_operation': 'withdrawal',
                    'admin_manual': True,
                    'description': reason,
                    'reference': reference,
                    'withdrawal_status': 'paid',
                    'external_payment': True,
                },
                lines=[
                    (accounts[LedgerAccount.Type.RESERVED], LedgerEntry.Side.DEBIT, amount),
                    (clearing, LedgerEntry.Side.CREDIT, amount),
                ],
            )
            withdrawal.settlement_journal = settlement_journal
            withdrawal.save(update_fields=['settlement_journal'])
    else:
        account_type = LedgerAccount.Type.ASSET if operation == 'deposit' else LedgerAccount.Type.EXPENSE
        account_code = f'admin:deposit-clearing:{currency}' if operation == 'deposit' else f'admin:balance-adjustment:{currency}'
        counter_account = system_account(
            code=account_code,
            currency=currency,
            account_type=account_type,
        )
        if operation in {'deposit', 'balance_credit'}:
            lines = [
                (counter_account, LedgerEntry.Side.DEBIT, amount),
                (available, LedgerEntry.Side.CREDIT, amount),
            ]
        else:
            if current_balance < amount:
                raise InsufficientFunds('The user does not have enough available balance for this adjustment.')
            lines = [
                (available, LedgerEntry.Side.DEBIT, amount),
                (counter_account, LedgerEntry.Side.CREDIT, amount),
            ]
        journal_type = 'admin_deposit' if operation == 'deposit' else 'admin_balance_adjustment'
        journal = post_journal(
            journal_type=journal_type,
            source_type='admin_wallet_operation',
            source_id=operation_id,
            actor=actor,
            idempotency=record,
            metadata={
                'admin_operation': operation,
                'admin_manual': True,
                'description': reason,
                'reference': reference,
                'withdrawal_status': None,
                'external_payment': False,
            },
            lines=lines,
        )
    updated_balance = account_balance(available)
    body = {
        'journal_id': str(settlement_journal.pk if settlement_journal else journal.pk),
        'operation': operation,
        'amount': str(amount),
        'currency': currency,
        'available_balance': str(updated_balance),
        'reserved_balance': str(account_balance(accounts[LedgerAccount.Type.RESERVED])),
        'withdrawal_id': str(withdrawal.pk) if operation == 'withdrawal' else None,
        'reservation_journal_id': str(journal.pk) if operation == 'withdrawal' else None,
        'settlement_journal_id': str(settlement_journal.pk) if settlement_journal else None,
        'status': payout_status if operation == 'withdrawal' else 'posted',
    }
    complete_idempotency(record, status_code=201, body=body)
    external_payment = None
    if operation == 'deposit':
        external_payment = False
    elif operation == 'withdrawal':
        external_payment = payout_status == 'paid'
    record_event(
        action=f'admin.wallet.{operation}',
        actor=actor,
        resource=withdrawal if operation == 'withdrawal' else wallet,
        request=request,
        metadata={
            'user_id': str(user.pk),
            'operation': operation,
            'amount': str(amount),
            'currency': currency,
            'reason': reason,
            'reference': reference,
            'payout_status': payout_status if operation == 'withdrawal' else None,
            'external_payment': external_payment,
            'payout_destination_provided': bool(payout_destination) if operation == 'withdrawal' else None,
            'journal_id': str(settlement_journal.pk if settlement_journal else journal.pk),
            'reservation_journal_id': str(journal.pk) if operation == 'withdrawal' else None,
            'available_balance_before': str(current_balance),
            'available_balance_after': str(updated_balance),
        },
    )
    return body, 201


@transaction.atomic
def post_journal(
    *,
    journal_type,
    source_type,
    source_id,
    lines,
    actor=None,
    idempotency=None,
    reversal_of=None,
    metadata=None,
):
    if len(lines) < 2:
        raise ValidationError('A journal must contain at least two entries.')
    totals = defaultdict(lambda: {LedgerEntry.Side.DEBIT: Decimal('0'), LedgerEntry.Side.CREDIT: Decimal('0')})
    normalized = []
    for account, side, amount in lines:
        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError('Ledger entry amounts must be valid decimals.')
        if (
            not amount.is_finite()
            or amount <= 0
            or amount.as_tuple().exponent < -9
            or amount >= Decimal('1000000000000')
        ):
            raise ValidationError('Ledger entry amounts must be finite and positive.')
        if side not in LedgerEntry.Side.values or not account.active:
            raise ValidationError('Ledger entry side or account is invalid.')
        currency = account.currency.upper()
        totals[currency][side] += amount
        normalized.append((account, side, amount, currency))
    for currency, sides in totals.items():
        if sides[LedgerEntry.Side.DEBIT] != sides[LedgerEntry.Side.CREDIT]:
            raise ValidationError(f'Journal is not balanced for {currency}.')
    journal = LedgerJournal.objects.create(
        journal_type=journal_type,
        source_type=source_type,
        source_id=str(source_id),
        metadata=metadata or {},
        actor=actor,
        idempotency=idempotency,
        reversal_of=reversal_of,
    )
    LedgerEntry.objects.bulk_create(
        [
            LedgerEntry(journal=journal, account=account, side=side, amount=amount, currency=currency)
            for account, side, amount, currency in normalized
        ]
    )
    journal.state = LedgerJournal.State.POSTED
    journal.posted_at = timezone.now()
    journal.save(update_fields=['state', 'posted_at'])
    return journal


@transaction.atomic
def reverse_journal(*, journal, actor=None, idempotency=None):
    original = LedgerJournal.objects.select_for_update().get(pk=journal.pk)
    if original.state != LedgerJournal.State.POSTED:
        raise ValidationError('Only a posted journal can be reversed.')
    if hasattr(original, 'reversal'):
        raise ValidationError('This journal already has a reversal.')
    lines = [
        (
            entry.account,
            LedgerEntry.Side.CREDIT if entry.side == LedgerEntry.Side.DEBIT else LedgerEntry.Side.DEBIT,
            entry.amount,
        )
        for entry in original.entries.select_related('account')
    ]
    return post_journal(
        journal_type='reversal',
        source_type='ledger_journal',
        source_id=original.pk,
        lines=lines,
        actor=actor,
        idempotency=idempotency,
        reversal_of=original,
    )
