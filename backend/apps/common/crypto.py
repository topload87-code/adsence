import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from apps.common.exceptions import ConfigurationUnavailable


def _cipher():
    key = getattr(settings, 'DATA_ENCRYPTION_KEY', '')
    if not key:
        if not (settings.DEBUG or getattr(settings, 'TESTING', False)):
            raise ConfigurationUnavailable('Sensitive-data encryption is not configured.')
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest()).decode()
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError):
        raise ConfigurationUnavailable('Sensitive-data encryption key is invalid.')


def encrypt_sensitive_value(value):
    return _cipher().encrypt(value.encode()).decode()


def decrypt_sensitive_value(value):
    try:
        return _cipher().decrypt(value.encode()).decode()
    except (InvalidToken, TypeError, ValueError):
        raise ConfigurationUnavailable('Stored sensitive data could not be decrypted.')
