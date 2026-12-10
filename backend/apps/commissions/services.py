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

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.business_rules.services import get_decimal_rule, get_rule
from apps.common.exceptions import ConfigurationUnavailable, StateConflict
from apps.commissions.models import Commission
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


_ROUNDING_MODES = {
    'ROUND_05UP': ROUND_05UP,
    'ROUND_CEILING': ROUND_CEILING,
    'ROUND_DOWN': ROUND_DOWN,
    'ROUND_FLOOR': ROUND_FLOOR,
    'ROUND_HALF_DOWN': ROUND_HALF_DOWN,
    'ROUND_HALF_EVEN': ROUND_HALF_EVEN,
    'ROUND_HALF_UP': ROUND_HALF_UP,
    'ROUND_UP': ROUND_UP,
}


@transaction.atomic
def calculate_commission(
    *,
    beneficiary,
    source_user,
    source_type,
    source_id,
    commission_type,
    base_amount,
    currency,
    rule_key,
):
    existing = Commission.objects.filter(
        beneficiary=beneficiary,
        source_type=source_type,
        source_id=str(source_id),
        commission_type=commission_type,
    ).first()
    if existing:
        return existing
    if beneficiary.pk == source_user.pk:
        raise ValidationError('A user cannot receive commission on their own activity.')
    try:
        base = Decimal(str(base_amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('The commission base amount is invalid.')
    if not base.is_finite() or base <= 0 or base >= Decimal('1000000000000') or base.as_tuple().exponent < -8:
        raise ValidationError('The commission base amount is invalid.')
    currency = currency.upper()
    rate, rule = get_decimal_rule(rule_key, currency)
    if rate < 0 or rate >= Decimal('1000000000000') or rate.as_tuple().exponent < -8:
        raise ConfigurationUnavailable('The configured commission rate is invalid.')
    precision, precision_rule = get_decimal_rule('currency.decimal_places', currency)
    rounding_rule = get_rule('currency.rounding_mode', currency)
    rounding_name = rounding_rule.value.get('value') if isinstance(rounding_rule.value, dict) else rounding_rule.value
    if precision != precision.to_integral_value() or precision < 0 or precision > 8 or rounding_name not in _ROUNDING_MODES:
        raise ConfigurationUnavailable('Commission currency precision or rounding is not configured correctly.')
    amount = (base * rate / Decimal('100')).quantize(
        Decimal(1).scaleb(-int(precision)),
        rounding=_ROUNDING_MODES[rounding_name],
    )
    if amount >= Decimal('1000000000000'):
        raise ConfigurationUnavailable('The calculated commission exceeds ledger precision.')
    snapshot = {
        'base_amount': str(base),
        'rate_version': rule.version,
        'currency_precision': int(precision),
        'currency_precision_version': precision_rule.version,
        'rounding_mode': rounding_name,
        'rounding_mode_version': rounding_rule.version,
    }
    commission = Commission.objects.create(
        beneficiary=beneficiary,
        source_user=source_user,
        source_type=source_type,
        source_id=str(source_id),
        commission_type=commission_type,
        rule_version=rule,
        rate_snapshot=rate,
        amount=amount,
        currency=currency,
        rule_snapshot=snapshot,
        status=Commission.Status.PENDING if amount > 0 else Commission.Status.VOID,
    )
    record_event(
        action='commission.calculated',
        actor=source_user,
        resource=commission,
        metadata=snapshot,
    )
    return commission


@transaction.atomic
def approve_commission(*, commission_id, reviewer, request=None):
    commission = Commission.objects.select_for_update().get(pk=commission_id)
    if commission.status != Commission.Status.PENDING:
        raise StateConflict('Only pending commissions can be approved.')
    commission.status = Commission.Status.APPROVED
    commission.approved_at = timezone.now()
    commission.save(update_fields=['status', 'approved_at'])
    record_event(action='commission.approved', actor=reviewer, resource=commission, request=request)
    return commission


@transaction.atomic
def pay_commission(*, commission_id, reviewer, idempotency_key, request=None):
    record, replayed = claim_idempotency(
        scope=f'commission-payout:{commission_id}',
        key=idempotency_key,
        request_hash=canonical_request_hash({'commission_id': str(commission_id)}),
        actor=reviewer,
    )
    if replayed:
        return Commission.objects.get(pk=record.result_body['commission_id'])
    commission = Commission.objects.select_for_update().get(pk=commission_id)
    if commission.status != Commission.Status.APPROVED:
        raise StateConflict('Only approved commissions can be paid.')
    if commission.amount <= 0:
        raise StateConflict('A zero-value commission cannot be paid.')
    wallet = ensure_wallet(commission.beneficiary, commission.currency)
    accounts = lock_wallet_accounts(wallet)
    expense = system_account(
        code=f'commission:expense:{commission.currency}',
        currency=commission.currency,
        account_type=LedgerAccount.Type.EXPENSE,
    )
    journal = post_journal(
        journal_type='commission_payout',
        source_type='commission',
        source_id=commission.pk,
        actor=reviewer,
        lines=[
            (expense, LedgerEntry.Side.DEBIT, commission.amount),
            (accounts[LedgerAccount.Type.AVAILABLE], LedgerEntry.Side.CREDIT, commission.amount),
        ],
    )
    commission.status = Commission.Status.PAID
    commission.paid_at = timezone.now()
    commission.ledger_journal = journal
    commission.save(update_fields=['status', 'paid_at', 'ledger_journal'])
    record_event(
        action='commission.paid',
        actor=reviewer,
        resource=commission,
        request=request,
        metadata={'journal_id': str(journal.pk), 'amount': str(commission.amount), 'currency': commission.currency},
    )
    complete_idempotency(
        record,
        status_code=200,
        body={'commission_id': str(commission.pk)},
    )
    return commission
