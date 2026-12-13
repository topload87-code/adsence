from rest_framework.exceptions import APIException


class ConfigurationUnavailable(APIException):
    status_code = 503
    default_code = 'configuration_unavailable'
    default_detail = 'A required business rule is not configured.'


class PaymentProviderUnavailable(APIException):
    status_code = 503
    default_code = 'payment_provider_unavailable'
    default_detail = 'Unable to process your payment at the moment. Please try again later.'


class IdempotencyConflict(APIException):
    status_code = 409
    default_code = 'idempotency_key_reused'
    default_detail = 'This idempotency key was already used with a different request.'


class StateConflict(APIException):
    status_code = 409
    default_code = 'state_conflict'
    default_detail = 'The resource is not in a state that permits this operation.'


class AuthenticationRequired(APIException):
    status_code = 401
    default_code = 'authentication_required'
    default_detail = 'Authentication is required.'


class InsufficientFunds(APIException):
    status_code = 409
    default_code = 'insufficient_funds'
    default_detail = 'The available balance is insufficient.'


def api_exception_handler(exc, context):
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.db import IntegrityError
    from rest_framework.exceptions import ValidationError as DRFValidationError

    from rest_framework.views import exception_handler

    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
        exc = DRFValidationError(detail)
    elif isinstance(exc, IntegrityError):
        exc = StateConflict('The request conflicts with an existing resource or state.')
    response = exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    if isinstance(data, dict):
        detail = data.get('detail') or data.get('non_field_errors')
        fields = {
            key: value
            for key, value in data.items()
            if key not in {'detail', 'code', 'non_field_errors'}
        }
        code = data.get('code') or getattr(exc, 'default_code', 'request_error')
    else:
        detail = data
        fields = {}
        code = getattr(exc, 'default_code', 'request_error')

    request = context.get('request')
    response.data = {
        'error': {
            'code': str(code),
            'message': str(detail or 'The request could not be completed.'),
            'fields': fields,
            'request_id': getattr(request, 'request_id', None),
        }
    }
    return response
