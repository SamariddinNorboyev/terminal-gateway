import hashlib
import secrets

from django.contrib.auth.hashers import make_password
from django.core.validators import RegexValidator
from django.db import models


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_secret(nbytes=24) -> str:
    return secrets.token_urlsafe(nbytes)


class Terminal(models.Model):
    """A face terminal reachable from this server through the WireGuard tunnel (e.g. http://10.8.5.2:8081)."""
    slug = models.SlugField(
        "URL name", max_length=40, unique=True,
        validators=[RegexValidator(r"\A[a-z0-9][a-z0-9_-]{0,39}\Z",
                                   "Lowercase letters, digits, - or _ only (e.g. entrance).")],
        help_text="Used in request URLs: /<name>/ISAPI/... Lowercase; typed capitals are lowered (e.g. entrance, exit)")
    name = models.CharField("Name", max_length=120)
    base_url = models.CharField(
        "Tunnel address", max_length=120,
        # only a site computer's tunnel address (10.8.<site>.2, site 1-254): never the server, never another network
        validators=[RegexValidator(r"\Ahttp://10\.8\.(?:[1-9]|[1-9]\d|1\d\d|2[0-4]\d|25[0-4])\.2:\d{4,5}\Z",
                                   "Only a site's tunnel address: http://10.8.<site>.2:<port>")],
        help_text="e.g. http://10.8.2.2:8081")
    expected_serial = models.CharField(
        "Serial number", max_length=80,
        help_text="Checked against the device before every write (full serial or its last part).")
    username = models.CharField("Terminal login", max_length=64,
                                help_text="A separate account created on the terminal for this gateway (not admin).")
    password_enc = models.TextField(editable=False, blank=True)
    is_active = models.BooleanField("Active", default=True)
    # set when the terminal answers 401: we stop sending until an admin saves a new password (no lockout loops)
    auth_failed_at = models.DateTimeField("Login failed at", null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["slug"]
        verbose_name = "terminal"
        verbose_name_plural = "terminals"

    def __str__(self):
        return f"{self.name} ({self.slug})"


class Programmer(models.Model):
    """An outside programmer's login. The password is generated, shown once, kept only as an Argon2 hash."""
    login = models.CharField("Login", max_length=64, unique=True,
                             validators=[RegexValidator(r"^[a-z0-9._-]{3,64}$", "Lowercase letters, digits, . _ -")])
    name = models.CharField("Who", max_length=120, blank=True)
    password_hash = models.CharField(max_length=256, editable=False, default="!")
    # bumped on every new password; a token minted with an older generation is refused (closes a reset race)
    password_generation = models.PositiveIntegerField(default=0, editable=False)
    is_active = models.BooleanField("Active", default=True)
    read_only = models.BooleanField("Read only", default=False,
                                    help_text="If ticked: can read, but not add or change persons or faces.")
    terminals = models.ManyToManyField(Terminal, verbose_name="Allowed terminals", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField("Last used", null=True, blank=True, editable=False)

    is_authenticated = True          # for DRF: request.user is a Programmer
    is_anonymous = False

    class Meta:
        ordering = ["login"]
        verbose_name = "programmer"
        verbose_name_plural = "programmers"

    def __str__(self):
        return self.login

    def set_new_password(self) -> str:
        """New random password; ends all tokens. Returns the plain password — show it once, never store it."""
        raw = new_secret(24)
        self.password_hash = make_password(raw)
        self.password_generation = models.F("password_generation") + 1
        self.save(update_fields=["password_hash", "password_generation"])
        self.refresh_from_db(fields=["password_generation"])
        self.tokens.all().delete()
        return raw


class Token(models.Model):
    programmer = models.ForeignKey(Programmer, on_delete=models.CASCADE, related_name="tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    password_generation = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class ActionLog(models.Model):
    """One row per ISAPI request: who, which terminal, what, result. No request or response bodies."""
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    programmer = models.ForeignKey(Programmer, null=True, on_delete=models.SET_NULL)
    terminal = models.ForeignKey(Terminal, null=True, on_delete=models.SET_NULL)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=200)
    status = models.PositiveSmallIntegerField()
    ip = models.GenericIPAddressField(null=True)

    class Meta:
        ordering = ["-at", "-id"]
        verbose_name = "request"
        verbose_name_plural = "request log"
