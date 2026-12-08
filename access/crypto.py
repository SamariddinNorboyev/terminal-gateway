"""Encrypts a terminal's own password at rest. The key is GATEWAY_ENCRYPTION_KEY (only in the gateway's .env)."""
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    if not settings.ENCRYPTION_KEY:
        raise ImproperlyConfigured("GATEWAY_ENCRYPTION_KEY is not set (see .env.example).")
    return Fernet(settings.ENCRYPTION_KEY.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise ImproperlyConfigured("Terminal password can't be decrypted — GATEWAY_ENCRYPTION_KEY changed?") from e
