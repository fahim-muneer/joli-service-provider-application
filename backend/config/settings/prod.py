import os

from django.core.exceptions import ImproperlyConfigured

from .base import *

from cryptography.fernet import Fernet

PAYOUT_ENCRYPTION_KEY = os.environ.get(
    "JOLI_PAYOUT_ENCRYPTION_KEY", ""
).strip()

try:
    Fernet(PAYOUT_ENCRYPTION_KEY.encode("ascii"))
except (ValueError, TypeError, UnicodeEncodeError):
    raise ImproperlyConfigured(
        "Production requires a valid JOLI_PAYOUT_ENCRYPTION_KEY."
    )


# Production requires explicit PostgreSQL connection settings.
for setting_name in ("NAME", "USER", "PASSWORD", "HOST"):
    if not DATABASES["default"].get(setting_name):
        raise ImproperlyConfigured(
            f"Production requires the database setting {setting_name}."
        )


# Production email must use authenticated SMTP.
if EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
    raise ImproperlyConfigured(
        "Production requires Django's SMTP email backend."
    )

if not EMAIL_HOST or not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD:
    raise ImproperlyConfigured(
        "Production requires EMAIL_HOST, EMAIL_HOST_USER, and EMAIL_HOST_PASSWORD."
    )

if not DEFAULT_FROM_EMAIL:
    raise ImproperlyConfigured(
        "Production requires DEFAULT_FROM_EMAIL."
    )

if not (EMAIL_USE_TLS or EMAIL_USE_SSL):
    raise ImproperlyConfigured(
        "Production SMTP must use TLS or SSL."
    )

if EMAIL_PORT <= 0 or EMAIL_TIMEOUT <= 0:
    raise ImproperlyConfigured(
        "EMAIL_PORT and EMAIL_TIMEOUT must be positive."
    )


# Production must never use Django's development fallback key.
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured(
        "Production requires a SECRET_KEY of at least 50 characters."
    )


# Production host and frontend configuration.
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("ALLOWED_HOSTS", "").split(",")
    if host.strip()
]

if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "Set ALLOWED_HOSTS in the production environment."
    )

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]


# HTTPS security.
DEBUG = False

SECURE_SSL_REDIRECT = (
    os.environ.get("SECURE_SSL_REDIRECT", "True").lower()
    in ("1", "true", "yes")
)

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

# Enable only after HTTPS is working throughout the deployment.
SECURE_HSTS_SECONDS = int(
    os.environ.get("SECURE_HSTS_SECONDS", "0")
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

# Enable only when a trusted reverse proxy sets this header.
if os.environ.get("SECURE_PROXY_SSL_HEADER_ENABLED", "").lower() in (
    "1", "true", "yes"
):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# Production static files.
STATIC_ROOT = BASE_DIR / "staticfiles"
