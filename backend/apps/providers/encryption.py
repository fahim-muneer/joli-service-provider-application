
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    key = getattr(settings, "PAYOUT_ENCRYPTION_KEY", "")

    if not key:
        raise ImproperlyConfigured(
            "JOLI_PAYOUT_ENCRYPTION_KEY is not configured."
        )

    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, TypeError, UnicodeEncodeError) as exc:
        raise ImproperlyConfigured(
            "JOLI_PAYOUT_ENCRYPTION_KEY is invalid."
        ) from exc


def encrypt_sensitive_value(value):
    if not value:
        return ""

    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_sensitive_value(ciphertext):
    if not ciphertext:
        return ""

    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise ImproperlyConfigured(
            "A payout destination value could not be decrypted. "
            "Check the configured encryption key and stored data."
        ) from exc
