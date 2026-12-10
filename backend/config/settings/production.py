import os
import re
from urllib.parse import unquote, urlparse

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured


def _fail_if_placeholder(name, value):
    normalized = value.lower()
    placeholders = ('replace-with-', 'replace-me', 'change-me', 'placeholder', 'example.com', '@localhost')
    if any(marker in normalized for marker in placeholders):
        raise ImproperlyConfigured(f'{name} must be replaced with a production value.')


def _environment_flag(name, default='0'):
    return os.getenv(name, default).strip().lower() in {'1', 'true', 'yes'}


if os.getenv('DJANGO_DEBUG', '0').strip().lower() in {'1', 'true', 'yes'}:
    raise ImproperlyConfigured('DJANGO_DEBUG must be disabled with production settings.')

required_variables = (
    'DJANGO_SECRET_KEY',
    'DJANGO_ALLOWED_HOSTS',
    'GOOGLE_OAUTH_CLIENT_ID',
    'DATABASE_URL',
    'REDIS_URL',
    'REDIS_PASSWORD',
    'TOTP_ENCRYPTION_KEY',
    'DATA_ENCRYPTION_KEY',
    'FRONTEND_BASE_URL',
    'EMAIL_HOST',
    'DEFAULT_FROM_EMAIL',
    'GOOGLE_OAUTH_CLIENT_ID',
)
missing_variables = [name for name in required_variables if not os.getenv(name, '').strip()]
if missing_variables:
    raise ImproperlyConfigured(
        'Production environment variables are required: ' + ', '.join(missing_variables)
    )

for name in (
    'DJANGO_SECRET_KEY',
    'DATABASE_URL',
    'REDIS_URL',
    'REDIS_PASSWORD',
    'TOTP_ENCRYPTION_KEY',
    'DATA_ENCRYPTION_KEY',
    'EMAIL_HOST_PASSWORD',
    'POSTGRES_PASSWORD',
    'FRONTEND_BASE_URL',
    'EMAIL_HOST',
    'EMAIL_HOST_USER',
    'DEFAULT_FROM_EMAIL',
    'DJANGO_ALLOWED_HOSTS',
):
    value = os.getenv(name, '').strip()
    if value:
        _fail_if_placeholder(name, value)

database_url = os.getenv('DATABASE_URL', '')
if urlparse(database_url).scheme not in {'postgres', 'postgresql', 'postgresql+psycopg'}:
    raise ImproperlyConfigured('DATABASE_URL must use PostgreSQL in production.')
if urlparse(os.getenv('REDIS_URL', '')).scheme not in {'redis', 'rediss'}:
    raise ImproperlyConfigured('REDIS_URL must use a Redis connection URL in production.')
redis_password = os.getenv('REDIS_PASSWORD', '')
if not re.fullmatch(r'[A-Za-z0-9._~-]{32,}', redis_password):
    raise ImproperlyConfigured(
        'REDIS_PASSWORD must contain at least 32 URL-safe characters in production.'
    )
redis_url = urlparse(os.getenv('REDIS_URL', ''))
if unquote(redis_url.password or '') != redis_password:
    raise ImproperlyConfigured('REDIS_PASSWORD must match the password in REDIS_URL.')

frontend_url = os.getenv('FRONTEND_BASE_URL', '')
if not frontend_url.startswith('https://'):
    raise ImproperlyConfigured('FRONTEND_BASE_URL must use HTTPS in production.')

email_backend = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
if email_backend != 'django.core.mail.backends.smtp.EmailBackend':
    raise ImproperlyConfigured('Production must use an SMTP email backend.')

from .base import *  # noqa: F403,E402

DEBUG = False
MIDDLEWARE = [
    MIDDLEWARE[0],
    'whitenoise.middleware.WhiteNoiseMiddleware',
    *MIDDLEWARE[1:],
]
ALLOWED_HOSTS = [host.strip() for host in os.environ['DJANGO_ALLOWED_HOSTS'].split(',') if host.strip()]
if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS must list explicit production hostnames.')
if any(host in {'localhost', '127.0.0.1'} for host in ALLOWED_HOSTS):
    raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS must not contain local development hosts.')
if '*' in CORS_ALLOWED_ORIGINS:
    raise ImproperlyConfigured('Credentialed CORS cannot use a wildcard origin.')
if not set(CORS_ALLOWED_ORIGINS).issubset(set(CSRF_TRUSTED_ORIGINS)):
    raise ImproperlyConfigured('Every credentialed CORS origin must also be a trusted CSRF origin.')
if any(not origin.startswith('https://') for origin in CORS_ALLOWED_ORIGINS + CSRF_TRUSTED_ORIGINS):
    raise ImproperlyConfigured('Production CORS and CSRF trusted origins must use HTTPS.')
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured('DJANGO_SECRET_KEY must contain at least 50 characters in production.')
for name, key in (
    ('TOTP_ENCRYPTION_KEY', TOTP_ENCRYPTION_KEY),
    ('DATA_ENCRYPTION_KEY', DATA_ENCRYPTION_KEY),
):
    try:
        Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured(f'{name} must be a valid Fernet key.') from exc

EMAIL_BACKEND = email_backend
if EMAIL_USE_TLS == EMAIL_USE_SSL:
    raise ImproperlyConfigured('Configure exactly one SMTP transport mode: TLS or SSL.')
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
try:
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '0'))
except ValueError as exc:
    raise ImproperlyConfigured('SECURE_HSTS_SECONDS must be a non-negative integer.') from exc
if SECURE_HSTS_SECONDS < 0:
    raise ImproperlyConfigured('SECURE_HSTS_SECONDS must be a non-negative integer.')
SECURE_HSTS_INCLUDE_SUBDOMAINS = _environment_flag('SECURE_HSTS_INCLUDE_SUBDOMAINS')
SECURE_HSTS_PRELOAD = _environment_flag('SECURE_HSTS_PRELOAD')
if SECURE_HSTS_SECONDS > 0 and not _environment_flag('ENABLE_LONG_LIVED_HSTS'):
    raise ImproperlyConfigured(
        'Set ENABLE_LONG_LIVED_HSTS=1 only after HTTPS has been verified on the production domain.'
    )
if SECURE_HSTS_PRELOAD:
    if SECURE_HSTS_SECONDS < 31536000 or not SECURE_HSTS_INCLUDE_SUBDOMAINS:
        raise ImproperlyConfigured(
            'HSTS preload requires one year or more and include-subdomains after a separate HTTPS review.'
        )
