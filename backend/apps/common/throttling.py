"""
Endpoint category trade-off:
- Authentication, registration, reset, verification, financial, withdrawal, deposit,
  contact, and PTC reward endpoints fail closed with 503 if distributed Redis is
  unavailable. This intentionally trades availability for abuse prevention.
- Normal read/write endpoints remain outside security-sensitive fail-closed classes
  and are not denied by this policy.
- Redis 503 behavior is not replaced by LocMemCache or process-local throttling.
"""

import logging
import threading
import time

from rest_framework.exceptions import APIException
from rest_framework.throttling import ScopedRateThrottle

logger = logging.getLogger(__name__)

_redis_failure_lock = threading.Lock()
_redis_failure_count = 0
_redis_failure_window_started = 0.0


def _record_redis_failure(exc):
    global _redis_failure_count, _redis_failure_window_started
    now = time.monotonic()
    with _redis_failure_lock:
        if now - _redis_failure_window_started >= 60:
            _redis_failure_count = 0
            _redis_failure_window_started = now
        _redis_failure_count += 1
        repeated = _redis_failure_count >= 5
    logger.error(
        'Redis-backed security throttle unavailable: %s',
        exc.__class__.__name__,
    )
    if repeated:
        logger.critical(
            'Redis-backed security throttling has failed repeatedly in the last 60 seconds.'
        )


class RedisUnavailable(APIException):
    status_code = 503
    default_detail = 'Security rate limiting is temporarily unavailable. Please try again later.'
    default_code = 'security_throttle_unavailable'


class SafeScopedRateThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:
            return True


class FailClosedScopedRateThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception as exc:
            _record_redis_failure(exc)
            raise RedisUnavailable()
