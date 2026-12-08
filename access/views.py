"""
POST /token                          {"login", "password"} → {"access_token", "token_type": "Bearer", "expires_in"}
ANY  /<terminal>/ISAPI/<path>        raw ISAPI, if (method, path, query, body) passes the allow-list (rules.py)
GET  /<terminal>/LOCALS/pic/<file>   an event snapshot or face photo (the path from pictureURL / faceURL), JPEG only

Every ISAPI request: Bearer token → programmer may use this terminal → rule allows the method, path and query →
writes need a non read-only programmer → the body is checked field by field → the terminal's serial number is
checked (cached for a few minutes) → sent through the tunnel to the rule's canonical path with the terminal's own
login → the answer is returned with a safe content type. Each request, and each failed login, is logged (no bodies).
"""
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import exceptions, status
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.parsers import JSONParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from . import isapi, rules, security
from .middleware import client_ip
from .models import ActionLog, Programmer, Terminal, Token, new_secret, token_hash

# compared against when the login doesn't exist, so a wrong login and a wrong password take as long
_DUMMY_HASH = make_password("not-a-real-password")
LOGIN_REJECTED = "The terminal rejected the gateway's login. An administrator must set a new password."
# what we pass back from a terminal: never its own content type (could be text/html on our origin)
_SAFE_TYPES = {"application/json": "application/json", "application/xml": "application/xml",
               "text/xml": "application/xml", "image/jpeg": "image/jpeg"}


class BearerAuthentication(BaseAuthentication):
    def authenticate(self, request):
        auth = get_authorization_header(request).split()
        if not auth or auth[0].lower() != b"bearer":
            return None
        if len(auth) != 2:
            raise exceptions.AuthenticationFailed("Send it as: Authorization: Bearer <token>.")
        token = Token.objects.select_related("programmer").filter(
            key_hash=token_hash(auth[1].decode(errors="replace")), expires_at__gt=timezone.now()).first()
        if (token is None or not token.programmer.is_active
                or token.password_generation != token.programmer.password_generation):
            raise exceptions.AuthenticationFailed("Token invalid or expired. Get a new one.")
        p = token.programmer
        now = timezone.now()
        if not p.last_used_at or now - p.last_used_at > timedelta(minutes=1):
            Programmer.objects.filter(pk=p.pk).update(last_used_at=now)
        return p, token

    def authenticate_header(self, request):
        return "Bearer"


class IsProgrammer(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.user, Programmer)


class TokenThrottle(SimpleRateThrottle):
    scope = "token"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class IsapiThrottle(SimpleRateThrottle):
    scope = "isapi"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


def _path_of(kwargs):
    """The terminal path a request asks for: /ISAPI/... or /LOCALS/pic/..."""
    return "/ISAPI/" + kwargs["rest"] if kwargs.get("rest") else "/" + (kwargs.get("pic") or "")


class _WriteThrottle(IsapiThrottle):
    """Counts only allowed write requests (add / change / disable a person, add a face)."""

    def allow_request(self, request, view):
        rule = rules.find(request.method, _path_of(view.kwargs), request.META.get("QUERY_STRING", ""))
        if rule is None or rule.kind != rules.WRITE:
            return True
        return super().allow_request(request, view)


class WriteMinuteThrottle(_WriteThrottle):
    scope = "write_minute"


class WriteDayThrottle(_WriteThrottle):
    scope = "write_day"


def _err(code, detail):
    return Response({"detail": detail}, status=code)


def _log(request, programmer, terminal, path, response):
    ActionLog.objects.create(programmer=programmer, terminal=terminal, method=request.method, path=path[:200],
                             status=response.status_code, ip=client_ip(request) or None)
    return response


class TokenView(APIView):
    authentication_classes = []
    throttle_classes = [TokenThrottle]
    parser_classes = [JSONParser]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        login = str(data.get("login") or "").strip()[:64]
        password = str(data.get("password") or "")[:256]
        ip = client_ip(request)
        if security.is_locked("login", login.lower()) or security.is_locked("ip", ip):
            return _log(request, None, None, "/token", _err(status.HTTP_429_TOO_MANY_REQUESTS, security.LOCKED))
        p = Programmer.objects.filter(login=login).first()
        generation = p.password_generation if p else 0
        ok = check_password(password, p.password_hash if p else _DUMMY_HASH)
        if p is None or not ok or not p.is_active:
            security.record_failure("login", login.lower())
            security.record_failure("ip", ip)
            return _log(request, None, None, "/token",
                        _err(status.HTTP_401_UNAUTHORIZED, "Wrong login or password."))
        security.clear("login", login.lower())
        lifetime = settings.GATEWAY["TOKEN_LIFETIME_SECONDS"]
        raw = new_secret(32)
        Token.objects.filter(programmer=p, expires_at__lte=timezone.now()).delete()
        # generation read before the password check: a reset in between makes this token useless at once
        Token.objects.create(programmer=p, key_hash=token_hash(raw), password_generation=generation,
                             expires_at=timezone.now() + timedelta(seconds=lifetime))
        return Response({"access_token": raw, "token_type": "Bearer", "expires_in": lifetime})


class IsapiProxyView(APIView):
    authentication_classes = [BearerAuthentication]
    permission_classes = [IsProgrammer]
    throttle_classes = [IsapiThrottle, WriteMinuteThrottle, WriteDayThrottle]
    http_method_names = ["get", "post", "put"]
    parser_classes = []                 # bodies are checked by rules.py and forwarded byte for byte

    def get(self, request, slug, rest=None, pic=None):
        return self._forward(request, slug, _path_of({"rest": rest, "pic": pic}))

    post = put = get

    def _forward(self, request, slug, path):
        programmer = request.user
        log = lambda terminal, response: _log(request, programmer, terminal, path, response)  # noqa: E731

        terminal = Terminal.objects.filter(slug=slug.lower(), is_active=True, programmer=programmer).first()
        if terminal is None:
            return log(None, _err(404, "No such terminal, or it is not assigned to you."))
        query = request.META.get("QUERY_STRING", "")
        rule = rules.find(request.method, path, query)
        if rule is None:
            return log(terminal, _err(403, "This ISAPI request is not on the allowed list."))
        if rule.kind == rules.WRITE and programmer.read_only:
            return log(terminal, _err(403, "Your login is read-only."))

        django_request = request._request
        body = django_request.body                       # read first: the form check below re-reads this copy
        content_type = request.META.get("CONTENT_TYPE", "")
        try:
            if rule.needs_form:
                rule.check_body(body, content_type, django_request.POST, django_request.FILES)
            else:
                rule.check_body(body, content_type)
        except rules.BodyRejected as e:
            return log(terminal, _err(403, f"Body not allowed: {e}"))
        except Exception:                               # a malformed multipart body
            return log(terminal, _err(400, "The request body could not be read."))

        if terminal.auth_failed_at:
            return log(terminal, _err(503, LOGIN_REJECTED))
        if not terminal.password_enc:
            return log(terminal, _err(503, "No password has been set for this terminal yet."))
        try:
            problem = self._check_serial(terminal)
            if problem:
                return log(terminal, problem)
            code, their_type, content = isapi.send(terminal, request.method, rule.path, query, body,
                                                   content_type or None)
        except requests.RequestException:
            return log(terminal, _err(504, "Terminal unreachable: the tunnel or the site computer may be offline."))
        except isapi.TooLarge:
            return log(terminal, _err(502, "The terminal's answer is too large."))
        if code == 401:
            self._lock(terminal)
            return log(terminal, _err(502, LOGIN_REJECTED))
        safe_type = _SAFE_TYPES.get(their_type.split(";")[0].strip().lower(), "application/octet-stream")
        resp = HttpResponse(content, status=code, content_type=safe_type)
        resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Cache-Control"] = "no-store"
        return log(terminal, resp)

    def _check_serial(self, terminal):
        """Before any request: is the device behind this tunnel address really this terminal? Cached briefly."""
        key = f"serial-ok:{terminal.pk}:{terminal.base_url}:{terminal.expected_serial}"
        if cache.get(key):
            return None
        code, _, content = isapi.send(terminal, "GET", "/ISAPI/System/deviceInfo")
        if code == 401:
            self._lock(terminal)
            return _err(502, LOGIN_REJECTED)
        actual = isapi.serial_of(content) if code == 200 else None
        if not isapi.serial_matches(actual, terminal.expected_serial):
            return _err(409, "The device behind the tunnel is not the expected terminal (serial mismatch). "
                             "Nothing was sent to it.")
        cache.set(key, True, settings.GATEWAY["SERIAL_CHECK_SECONDS"])
        return None

    @staticmethod
    def _lock(terminal):
        Terminal.objects.filter(pk=terminal.pk).update(auth_failed_at=timezone.now())
