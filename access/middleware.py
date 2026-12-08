"""The admin panel answers only GATEWAY_ADMIN_ALLOWED_IPS — a second lock behind nginx's own allow rule."""
from django.conf import settings
from django.http import JsonResponse
from rest_framework.settings import api_settings


def client_ip(request):
    """The client's IP as the nearest trusted proxy (nginx) saw it: the right-most X-Forwarded-For entries are
    added by our proxies, so with NUM_PROXIES=1 the last entry is the real client."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    proxies = api_settings.NUM_PROXIES
    if xff and proxies:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-min(proxies, len(parts))]
    return request.META.get("REMOTE_ADDR") or ""


class AdminIPMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        allowed = settings.GATEWAY["ADMIN_ALLOWED_IPS"]
        if allowed and request.path.startswith("/admin") and client_ip(request) not in allowed:
            return JsonResponse({"detail": "Not found."}, status=404)
        return self.get_response(request)
