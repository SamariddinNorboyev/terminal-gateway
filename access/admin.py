"""
Admin panel. Programmer passwords: generated, shown ONCE on a page that isn't stored anywhere (not in messages,
not in the session), kept only as an Argon2 hash; the only option later is a new password. Terminal passwords:
typed in by the admin, stored encrypted, never shown again.
"""
from django import forms
from django.contrib import admin
from django.template.response import TemplateResponse

from . import crypto
from .models import ActionLog, Programmer, Terminal


def _show_password(request, admin_obj, programmer, raw):
    context = {**admin_obj.admin_site.each_context(request), "programmer": programmer, "password": raw,
               "opts": admin_obj.model._meta, "title": "Password — shown once"}
    response = TemplateResponse(request, "admin/access/new_password.html", context)
    response["Cache-Control"] = "no-store"
    return response


@admin.register(Programmer)
class ProgrammerAdmin(admin.ModelAdmin):
    list_display = ("login", "name", "is_active", "read_only", "terminal_list", "last_used_at")
    list_filter = ("is_active", "read_only")
    search_fields = ("login", "name")
    filter_horizontal = ("terminals",)
    fields = ("login", "name", "is_active", "read_only", "terminals", "created_at", "last_used_at")
    readonly_fields = ("created_at", "last_used_at")
    actions = ["new_password"]

    @admin.display(description="Terminals")
    def terminal_list(self, obj):
        return ", ".join(t.slug for t in obj.terminals.all()) or "—"

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (("login",) if obj else ())

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and not obj.is_active:
            obj.tokens.all().delete()          # blocked: current tokens stop at once

    def response_add(self, request, obj, post_url_continue=None):
        return _show_password(request, self, obj, obj.set_new_password())

    @admin.action(description="Generate a new password (old password and tokens stop working)",
                  permissions=["change"])
    def new_password(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Select exactly one: the password is shown only once.", level="error")
            return None
        p = queryset.get()
        return _show_password(request, self, p, p.set_new_password())


class TerminalForm(forms.ModelForm):
    new_password = forms.CharField(
        label="Terminal password", required=False, strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text="Password of the gateway's account on the terminal. Stored encrypted, never shown again. "
                  "Leave empty to keep the current one.")

    class Meta:
        model = Terminal
        fields = ("slug", "name", "base_url", "expected_serial", "username", "is_active")

    def clean_slug(self):
        return (self.cleaned_data.get("slug") or "").strip().lower()

    def clean(self):
        data = super().clean()
        if not self.instance.pk and not data.get("new_password"):
            self.add_error("new_password", "A new terminal needs a password.")
        return data


@admin.register(Terminal)
class TerminalAdmin(admin.ModelAdmin):
    form = TerminalForm
    list_display = ("slug", "name", "base_url", "expected_serial", "is_active", "login_state")
    fields = ("slug", "name", "base_url", "expected_serial", "username", "new_password", "is_active",
              "login_state")
    readonly_fields = ("login_state",)

    @admin.display(description="Terminal login")
    def login_state(self, obj):
        if obj is None or not obj.pk:
            return "—"
        if obj.auth_failed_at:
            return f"REJECTED ({obj.auth_failed_at:%Y-%m-%d %H:%M}) — set a new password"
        return "password saved" if obj.password_enc else "no password"

    def save_model(self, request, obj, form, change):
        raw = form.cleaned_data.get("new_password")
        if raw:
            obj.password_enc = crypto.encrypt(raw)
            obj.auth_failed_at = None          # a new password lifts the stop after a 401
        super().save_model(request, obj, form, change)


@admin.register(ActionLog)
class ActionLogAdmin(admin.ModelAdmin):
    list_display = ("at", "programmer", "terminal", "method", "path", "status", "ip")
    list_filter = ("status", "terminal", "programmer")
    search_fields = ("path",)
    date_hierarchy = "at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
