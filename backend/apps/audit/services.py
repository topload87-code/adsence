from collections.abc import Mapping

from apps.audit.models import AuditEvent


_REDACTED = '[redacted]'
_SENSITIVE_KEYS = {
    'authorization',
    'cookie',
    'password',
    'password_confirmation',
    'secret',
    'token',
    'totp',
    'recovery_code',
    'payout_destination',
    'payout_destination_encrypted',
    'card_number',
    'cvv',
}


def _sanitize(value):
    if isinstance(value, Mapping):
        return {
            str(key): _REDACTED if str(key).lower() in _SENSITIVE_KEYS else _sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def record_event(
    *,
    action,
    actor=None,
    resource=None,
    request=None,
    outcome=AuditEvent.Outcome.SUCCESS,
    metadata=None,
):
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        resource_type=resource._meta.label_lower if resource is not None else '',
        resource_id=str(resource.pk) if resource is not None else '',
        request_id=getattr(request, 'request_id', '') if request is not None else '',
        outcome=outcome,
        metadata=_sanitize(metadata or {}),
    )
