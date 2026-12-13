from unittest.mock import patch

from django.test import SimpleTestCase

from apps.common.throttling import FailClosedScopedRateThrottle, RedisUnavailable


class FailClosedThrottleTests(SimpleTestCase):
    def setUp(self):
        self.throttle = FailClosedScopedRateThrottle()

    @patch('rest_framework.throttling.ScopedRateThrottle.allow_request', return_value=True)
    def test_available_redis_allows_request(self, allow_request):
        self.assertTrue(self.throttle.allow_request(object(), object()))

    @patch(
        'rest_framework.throttling.ScopedRateThrottle.allow_request',
        side_effect=TimeoutError('redis timed out'),
    )
    def test_redis_timeout_fails_closed(self, allow_request):
        with self.assertRaises(RedisUnavailable):
            self.throttle.allow_request(object(), object())

    @patch(
        'rest_framework.throttling.ScopedRateThrottle.allow_request',
        side_effect=ConnectionError('redis unavailable'),
    )
    def test_redis_unavailable_fails_closed(self, allow_request):
        with self.assertRaises(RedisUnavailable):
            self.throttle.allow_request(object(), object())

    @patch(
        'rest_framework.throttling.ScopedRateThrottle.allow_request',
        side_effect=PermissionError('authentication failed'),
    )
    def test_redis_authentication_failure_fails_closed(self, allow_request):
        with self.assertRaises(RedisUnavailable):
            self.throttle.allow_request(object(), object())
