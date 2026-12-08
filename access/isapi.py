"""Sends one request to a terminal through the tunnel, logging in with the terminal's own (encrypted) account."""
import re

import requests
from django.conf import settings
from requests.auth import HTTPDigestAuth

from .crypto import decrypt

_SERIAL = re.compile(rb"<serialNumber>\s*([^<\s]+)\s*</serialNumber>")


class TooLarge(Exception):
    """The terminal's answer is bigger than MAX_RESPONSE_BYTES."""


def send(terminal, method, path, query="", body=b"", content_type=None):
    """Returns (status, content_type, content). Raises requests.RequestException when the tunnel/terminal can't be
    reached, TooLarge when the answer is too big."""
    url = terminal.base_url.rstrip("/") + path + (f"?{query}" if query else "")
    headers = {"Content-Type": content_type} if content_type else {}
    cfg = settings.GATEWAY
    r = requests.request(
        method, url, data=body or None, headers=headers,
        auth=HTTPDigestAuth(terminal.username, decrypt(terminal.password_enc)),
        timeout=(cfg["CONNECT_TIMEOUT"], cfg["READ_TIMEOUT"]), allow_redirects=False, stream=True)
    try:
        chunks, size = [], 0
        for chunk in r.iter_content(64 * 1024):
            size += len(chunk)
            if size > cfg["MAX_RESPONSE_BYTES"]:
                raise TooLarge()
            chunks.append(chunk)
        return r.status_code, r.headers.get("Content-Type", ""), b"".join(chunks)
    finally:
        r.close()


def serial_of(response_content: bytes):
    """The serialNumber from a /ISAPI/System/deviceInfo answer (XML), or None."""
    m = _SERIAL.search(response_content or b"")
    return m.group(1).decode(errors="replace") if m else None


MIN_SERIAL_PART = 6


def serial_matches(actual, expected):
    """Admins may enter the full serial or its last part (at least 6 characters, as the sticker/screen shows)."""
    expected = (expected or "").strip()
    return bool(actual) and len(expected) >= MIN_SERIAL_PART and (actual == expected or actual.endswith(expected))
