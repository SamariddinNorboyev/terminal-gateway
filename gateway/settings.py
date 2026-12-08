"""
terminal-gateway — a small, self-contained service (own folder, own systemd service, own database file)
that lets outside programmers send *allowed* ISAPI requests to a workshop's Hikvision face terminals through a
WireGuard tunnel. See README.md.

Settings come from environment variables only. In production systemd loads them from the gateway's own `.env`
(EnvironmentFile=); see `.env.example` for the list. Nothing here reads a `.env` file itself.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
VAR_DIR = Path(os.environ.get("GATEWAY_VAR_DIR", BASE_DIR / "var"))


def _env_list(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


DEBUG = os.environ.get("GATEWAY_DEBUG", "") == "1"
SECRET_KEY = os.environ.get("GATEWAY_SECRET_KEY") or ("dev-only-not-secret" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("GATEWAY_SECRET_KEY is not set (see .env.example).")
# Fernet key that encrypts the terminals' own passwords in the database (see access/crypto.py)
ENCRYPTION_KEY = os.environ.get("GATEWAY_ENCRYPTION_KEY", "")

ALLOWED_HOSTS = _env_list("GATEWAY_ALLOWED_HOSTS", "127.0.0.1,localhost")
CSRF_TRUSTED_ORIGINS = _env_list("GATEWAY_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "access",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "access.middleware.AdminIPMiddleware",
    "access.security.AdminLoginLockMiddleware",
]

ROOT_URLCONF = "gateway.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "gateway.wsgi.application"

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": VAR_DIR / "gateway.sqlite3"}}
# shared by all gunicorn workers, so rate limits count across them
CACHES = {"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
                      "LOCATION": str(VAR_DIR / "cache")}}

# Argon2 first: admin and programmer passwords are one-way hashes nobody can read back
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("GATEWAY_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = Path(os.environ.get("GATEWAY_STATIC_ROOT", BASE_DIR / "static"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# face photos go through as multipart; keep requests small
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

if not DEBUG:
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
# admin sessions: 2 hours at most, gone when the browser closes, never sent cross-site
SESSION_COOKIE_AGE = 60 * 60 * 2
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Strict"
CSRF_COOKIE_HTTPONLY = True
# same-origin, not no-referrer: with no-referrer browsers send "Origin: null" on form posts and the CSRF check
# fails (admin can't save). same-origin still sends nothing to other sites.
SECURE_REFERRER_POLICY = "same-origin"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "access.errors.exception_handler",
    "URL_FORMAT_OVERRIDE": None,                 # ?format= is ISAPI's, not DRF's
    "NUM_PROXIES": int(os.environ.get("GATEWAY_NUM_PROXIES", "1")),   # nginx in front
    "DEFAULT_THROTTLE_RATES": {
        "token": os.environ.get("GATEWAY_RATE_TOKEN", "10/minute"),
        "isapi": os.environ.get("GATEWAY_RATE_ISAPI", "120/minute"),
        # writes (add / change / disable a person, add a face) per programmer, on top of the ISAPI limit
        "write_minute": os.environ.get("GATEWAY_RATE_WRITE_MINUTE", "30/minute"),
        "write_day": os.environ.get("GATEWAY_RATE_WRITE_DAY", "500/day"),
    },
}

GATEWAY = {
    "TOKEN_LIFETIME_SECONDS": int(os.environ.get("GATEWAY_TOKEN_LIFETIME_SECONDS", "3600")),
    # re-read a terminal's serial number at most this often before writes
    "SERIAL_CHECK_SECONDS": int(os.environ.get("GATEWAY_SERIAL_CHECK_SECONDS", "600")),
    "CONNECT_TIMEOUT": int(os.environ.get("GATEWAY_CONNECT_TIMEOUT", "5")),
    "READ_TIMEOUT": int(os.environ.get("GATEWAY_READ_TIMEOUT", "20")),
    "MAX_RESPONSE_BYTES": int(os.environ.get("GATEWAY_MAX_RESPONSE_BYTES", str(20 * 1024 * 1024))),
    # the admin panel answers only these client IPs (checked here too, not only in nginx); empty = no IP check
    "ADMIN_ALLOWED_IPS": _env_list("GATEWAY_ADMIN_ALLOWED_IPS"),
    # brute-force locks (access/security.py)
    "LOCK_AFTER_LOGIN": int(os.environ.get("GATEWAY_LOCK_AFTER_LOGIN", "10")),
    "LOCK_AFTER_ADMIN": int(os.environ.get("GATEWAY_LOCK_AFTER_ADMIN", "5")),
    "LOCK_SECONDS": int(os.environ.get("GATEWAY_LOCK_SECONDS", "900")),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

# HSTS and the HTTP->HTTPS redirect are set by nginx (deploy/nginx-terminal-gateway.conf).
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]
