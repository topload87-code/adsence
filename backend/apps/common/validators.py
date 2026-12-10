import re
from decimal import Decimal, InvalidOperation

from rest_framework.exceptions import ValidationError


CURRENCY_PATTERN = re.compile(r'^[A-Z]{3}$')


def validate_currency_code(value):
    value = str(value).upper()
    if not CURRENCY_PATTERN.fullmatch(value):
        raise ValidationError({'currency': 'Use a three-letter ISO currency code.'})
    return value


def parse_positive_decimal(value, field='amount'):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({field: 'Enter a valid decimal amount.'})
    if not amount.is_finite() or amount <= 0:
        raise ValidationError({field: 'Amount must be greater than zero.'})
    return amount
