import os
import json
import sys
from pathlib import Path

import dj_database_url
from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent
TESTING = 'test' in sys.argv or 'pytest' in sys.modules

DEBUG = os.getenv('DJANGO_DEBUG', '0').strip().lower() in {'1', 'true', 'yes'}
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if DEBUG or TESTING:
        SECRET_KEY = 'local-only-not-for-production'
    else:
        raise ImproperlyConfigured('DJANGO_SECRET_KEY must be configured outside debug/test.')

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv('CORS_ALLOWED_ORIGINS', '').split(',')
    if origin.strip()
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'django_filters',
    'drf_spectacular',
    'corsheaders',
    'axes',
    'apps.common.apps.CommonConfig',
    'apps.accounts.apps.AccountsConfig',
    'apps.authentication.apps.AuthenticationConfig',
    'apps.profiles.apps.ProfilesConfig',
    'apps.wallet.apps.WalletConfig',
    'apps.deposits.apps.DepositsConfig',
    'apps.withdrawals.apps.WithdrawalsConfig',
    'apps.transactions.apps.TransactionsConfig',
    'apps.payment_providers.apps.PaymentProvidersConfig',
    'apps.plans.apps.PlansConfig',
    'apps.ptc.apps.PtcConfig',
    'apps.referrals.apps.ReferralsConfig',
    'apps.commissions.apps.CommissionsConfig',
    'apps.tickets.apps.TicketsConfig',
    'apps.blog.apps.BlogConfig',
    'apps.contact.apps.ContactConfig',
    'apps.policies.apps.PoliciesConfig',
    'apps.notifications.apps.NotificationsConfig',
    'apps.audit.apps.AuditConfig',
    'apps.business_rules.apps.BusinessRulesConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'apps.common.middleware.RequestIdMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',
]
CSRF_FAILURE_VIEW = 'apps.common.csrf.csrf_failure'

ROOT_URLCONF = 'config.urls'
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]
WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

database_url = os.getenv('DATABASE_URL')
if database_url:
    DATABASES = {
        'default': dj_database_url.parse(
            database_url,
            conn_max_age=60,
            conn_health_checks=True,
            ssl_require=not DEBUG,
        )
    }
elif DEBUG or TESTING:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
else:
    raise ImproperlyConfigured('DATABASE_URL must point to PostgreSQL outside debug/test.')

redis_url = os.getenv('REDIS_URL', '').strip()
if redis_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': redis_url,
            'TIMEOUT': 300,
        }
    }
elif DEBUG or TESTING:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'adsenze-local'}}
else:
    raise ImproperlyConfigured('REDIS_URL is required in production for shared throttling and lockout state.')

AUTH_USER_MODEL = 'accounts.User'
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1
AXES_RESET_ON_SUCCESS = True
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_USERNAME_FORM_FIELD = 'username'
AXES_LOCKOUT_PARAMETERS = [['ip_address', 'username']]
AXES_LOCKOUT_CALLABLE = 'apps.authentication.lockout.api_lockout'
AXES_ENABLE_ACCESS_FAILURE_LOG = True

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
PASSWORD_RESET_TIMEOUT = 3600

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['apps.common.permissions.AuthenticatedPermission'],
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'apps.common.pagination.StandardPagination',
    'PAGE_SIZE': 25,
    'DEFAULT_SCHEMA_CLASS': 'apps.common.schema.StandardApiSchema',
    'EXCEPTION_HANDLER': 'apps.common.exceptions.api_exception_handler',
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '120/hour',
        'user': '1200/hour',
        'auth_login': '10/hour',
        'auth_register': '5/hour',
        'auth_reset': '5/hour',
        'deposit_quote': '60/hour',
        'contact': '5/hour',
        'financial': '30/hour',
        'ptc_click': '120/hour',
    },
    'COERCE_DECIMAL_TO_STRING': True,
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Adsenze API',
    'DESCRIPTION': 'Versioned API for account, wallet, PTC, content and support services.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
}

EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'no-reply@localhost')
FRONTEND_BASE_URL = os.getenv('FRONTEND_BASE_URL', 'http://localhost:5173').rstrip('/')
SANDBOX_ONLY = os.getenv('SANDBOX_ONLY', '1').strip().lower() in {'1', 'true', 'yes'}
GOOGLE_OAUTH_CLIENT_ID = os.getenv('GOOGLE_OAUTH_CLIENT_ID', '').strip()


def _json_environment_mapping(name, default):
    raw_value = os.getenv(name, '').strip()
    if not raw_value:
        return default
    try:
        value = json.loads(raw_value)
    except json.JSONDecodeError as error:
        raise ImproperlyConfigured(f'{name} must contain valid JSON.') from error
    if not isinstance(value, dict):
        raise ImproperlyConfigured(f'{name} must contain a JSON object.')
    return value


CRYPTO_DEPOSIT_WALLETS = _json_environment_mapping('CRYPTO_DEPOSIT_WALLETS', {})
if any(
    not isinstance(asset, str)
    or not asset.isalpha()
    or len(asset) > 16
    or not isinstance(networks, dict)
    or any(
        not isinstance(network, str)
        or not network.strip()
        or len(network) > 64
        or not isinstance(address, str)
        or not address.strip()
        or len(address) > 256
        for network, address in networks.items()
    )
    for asset, networks in CRYPTO_DEPOSIT_WALLETS.items()
):
    raise ImproperlyConfigured('CRYPTO_DEPOSIT_WALLETS must map asset codes to network/address objects.')

WITHDRAWAL_NETWORKS = _json_environment_mapping(
    'WITHDRAWAL_NETWORKS',
    {'USD': 'bank_transfer', 'BTC': 'bitcoin', 'TON': 'ton'},
)
if any(
    not isinstance(currency, str)
    or currency.upper() not in {'USD', 'BTC', 'TON'}
    or not isinstance(network, str)
    or not network.strip()
    or len(network) > 64
    for currency, network in WITHDRAWAL_NETWORKS.items()
):
    raise ImproperlyConfigured('WITHDRAWAL_NETWORKS must map USD, BTC, or TON to a network name.')
WITHDRAWAL_NETWORKS = {currency.upper(): network.strip() for currency, network in WITHDRAWAL_NETWORKS.items()}
TOTP_ENCRYPTION_KEY = os.getenv('TOTP_ENCRYPTION_KEY', '')
DATA_ENCRYPTION_KEY = os.getenv('DATA_ENCRYPTION_KEY', '')
if not DEBUG and not TESTING and not TOTP_ENCRYPTION_KEY:
    raise ImproperlyConfigured('TOTP_ENCRYPTION_KEY must be configured outside debug/test.')
if not DEBUG and not TESTING and not DATA_ENCRYPTION_KEY:
    raise ImproperlyConfigured('DATA_ENCRYPTION_KEY must be configured outside debug/test.')

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_ROOT = Path(os.getenv('MEDIA_ROOT', str(BASE_DIR / 'private-media'))).resolve()
MEDIA_URL = '/private-media/'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', '1').strip().lower() in {'1', 'true', 'yes'}
EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', '0').strip().lower() in {'1', 'true', 'yes'}
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_TIMEOUT = int(os.getenv('EMAIL_TIMEOUT', '10'))

SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = not DEBUG
CSRF_USE_SESSIONS = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
X_FRAME_OPTIONS = 'DENY'
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 31_536_000 if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_HEADERS = (*default_headers, 'idempotency-key')
if DEBUG:
    for origin in ('http://localhost:5173', 'http://127.0.0.1:5173'):
        if origin not in CORS_ALLOWED_ORIGINS:
            CORS_ALLOWED_ORIGINS.append(origin)
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)

LOG_LEVEL = os.getenv('DJANGO_LOG_LEVEL', 'INFO').upper()
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '{levelname} {asctime} {name} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        'django': {'handlers': ['console'], 'level': LOG_LEVEL, 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
        'django.security': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
        'apps': {'handlers': ['console'], 'level': LOG_LEVEL, 'propagate': False},
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
