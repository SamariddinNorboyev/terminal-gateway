"""Every error is short JSON {"detail": "<sentence>"} — DRF errors, unknown URLs and crashes alike."""
from django.http import JsonResponse
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_handler

MESSAGES = {
    exceptions.NotAuthenticated: "No token sent. Header: Authorization: Bearer <token>.",
    exceptions.MethodNotAllowed: "This method is not allowed.",
    exceptions.UnsupportedMediaType: "This content type is not accepted.",
    exceptions.ParseError: "The request body could not be read.",
}


def exception_handler(exc, context):
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.Throttled):
        wait = int(exc.wait or 1)
        response.data = {"detail": f"Too many requests. Try again in {wait} s."}
    elif type(exc) in MESSAGES:
        response.data = {"detail": MESSAGES[type(exc)]}
    elif not (isinstance(response.data, dict) and isinstance(response.data.get("detail"), str)):
        response.data = {"detail": "Bad request."}
    return response


def not_found(request, exception=None):
    return JsonResponse({"detail": "Not found."}, status=404)


def server_error(request):
    return JsonResponse({"detail": "Server error. Try again later."}, status=500)


def bad_request(request, exception=None):
    return JsonResponse({"detail": "Bad request."}, status=400)


def permission_denied(request, exception=None):
    return JsonResponse({"detail": "Forbidden."}, status=403)
