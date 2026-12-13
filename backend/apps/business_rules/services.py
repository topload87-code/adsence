from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.business_rules.models import RuleVersion
from apps.common.exceptions import ConfigurationUnavailable


def get_rule(key, currency='', scope='global'):
    now = timezone.now()
    versions = RuleVersion.objects.filter(
        key=key,
        scope=scope,
        active=True,
        effective_from__lte=now,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=now))
    if currency:
        rule = versions.filter(currency=currency.upper()).order_by('-version').first()
        if rule is None:
            rule = versions.filter(currency='').order_by('-version').first()
    else:
        rule = versions.filter(currency='').order_by('-version').first()
    if rule is None:
        raise ConfigurationUnavailable(f'Required rule "{key}" is not configured.')
    return rule


def get_decimal_rule(key, currency='', scope='global'):
    rule = get_rule(key, currency=currency, scope=scope)
    value = rule.value.get('value') if isinstance(rule.value, dict) else rule.value
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ConfigurationUnavailable(f'Required rule "{key}" has an invalid value.')
    if not number.is_finite():
        raise ConfigurationUnavailable(f'Required rule "{key}" has an invalid value.')
    return number, rule
