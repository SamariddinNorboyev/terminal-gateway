"""
Brute-force locks, counted in the shared cache (so all gunicorn workers see the same numbers).

- Programmer logins (POST /token): a login is locked after GATEWAY_LOCK_AFTER_LOGIN failures, an IP after three
  times that many. The lock lasts GATEWAY_LOCK_SECONDS after the last failure; a correct password does not open it
  early. A success clears the login's counter.
- Admin logins (/admin/login/): the same, with GATEWAY_LOCK_AFTER_ADMIN failures per username and twice that per IP.

Locked requests get 429 and never reach the password check.
"""
import hashlib

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.http import JsonResponse

from .middleware import client_ip

LOCKED = "Too many failed logins. Try again later."


def _key(kind, who):
    return "lock:%s:%s" % (kind, hashlib.sha256(str(who).encode()).hexdigest())


def _limit(kind):
    g = settings.GATEWAY
    return {"login": g["LOCK_AFTER_LOGIN"], "ip": g["LOCK_AFTER_LOGIN"] * 3,
            "admin_user": g["LOCK_AFTER_ADMIN"], "admin_ip": g["LOCK_AFTER_ADMIN"] * 2}[kind]


def is_locked(kind, who):
    return bool(who) and cache.get(_key(kind, who), 0) >= _limit(kind)


def record_failure(kind, who):
    if who:
        k = _key(kind, who)
        cache.set(k, cache.get(k, 0) + 1, settings.GATEWAY["LOCK_SECONDS"])


def clear(kind, who):
    cache.delete(_key(kind, who))


# --- admin login -------------------------------------------------------------------------------------------

def _admin_username(request):
    return (request.POST.get("username") or "").strip().lower()[:150]


class AdminLoginLockMiddleware:
    """Refuses POST /admin/login/ while the username or the client IP is locked."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path == "/admin/login/":
            if is_locked("admin_user", _admin_username(request)) or is_locked("admin_ip", client_ip(request)):
                return JsonResponse({"detail": LOCKED}, status=429)
        return self.get_response(request)


def _on_failed(sender, credentials, request=None, **kwargs):
    if request is not None:
        record_failure("admin_user", str(credentials.get("username") or "").strip().lower()[:150])
        record_failure("admin_ip", client_ip(request))


def _on_logged_in(sender, request, user, **kwargs):
    clear("admin_user", user.get_username().strip().lower()[:150])


def connect_signals():
    user_login_failed.connect(_on_failed, dispatch_uid="tgw-admin-login-failed")
    user_logged_in.connect(_on_logged_in, dispatch_uid="tgw-admin-logged-in")
