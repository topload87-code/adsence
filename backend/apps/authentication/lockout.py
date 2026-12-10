from django.http import JsonResponse


def api_lockout(request, credentials=None, *args, **kwargs):
    request_id = getattr(request, 'request_id', None)
    return JsonResponse(
        {
            'error': {
                'code': 'login_rate_limited',
                'message': 'Too many unsuccessful login attempts. Try again later.',
                'fields': {},
                'request_id': request_id,
            }
        },
        status=429,
    )
