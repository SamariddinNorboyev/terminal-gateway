"""Gateway tests against a fake terminal (requests.request is replaced; nothing leaves this machine)."""
import json
from datetime import timedelta
from unittest import mock

import requests
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import F
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from . import crypto
from .models import ActionLog, Programmer, Terminal, Token

KEY = Fernet.generate_key().decode()
HIGH_RATES = {"token": "1000/minute", "isapi": "1000/minute", "write_minute": "1000/minute", "write_day": "10000/day"}
DEVICE_INFO = (b'<?xml version="1.0" encoding="UTF-8"?><DeviceInfo><deviceName>Entrance</deviceName>'
               b'<model>DS-K1T343MFWX</model><serialNumber>DS-K1T343MFWX20240101V043800ENFAB12345</serialNumber>'
               b'</DeviceInfo>')


class FakeResponse:
    def __init__(self, status=200, content=b'{"ok":true}', ctype="application/json"):
        self.status_code, self.content, self.headers = status, content, {"Content-Type": ctype}
        self.closed = False

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]

    def close(self):
        self.closed = True


class FakeTerminal:
    """Records what reaches the 'terminal' and answers like one."""

    def __init__(self, serial_reply=DEVICE_INFO, status=200, fail=False, content=b'{"ok":true}',
                 ctype="application/json"):
        self.calls, self.serial_reply, self.status, self.fail = [], serial_reply, status, fail
        self.content, self.ctype = content, ctype

    def __call__(self, method, url, data=None, headers=None, auth=None, timeout=None, allow_redirects=None,
                 stream=None):
        self.calls.append({"method": method, "url": url, "data": data, "headers": headers,
                           "user": auth.username, "password": auth.password, "redirects": allow_redirects})
        if self.fail:
            raise requests.ConnectionError("tunnel down")
        if url.split("?")[0].endswith("/ISAPI/System/deviceInfo"):
            return FakeResponse(200, self.serial_reply, "application/xml")
        return FakeResponse(self.status, self.content, self.ctype)

    def paths(self):
        return [x["url"].split(":808", 1)[1][1:] for x in self.calls]


@override_settings(ENCRYPTION_KEY=KEY, REST_FRAMEWORK={
    "DEFAULT_AUTHENTICATION_CLASSES": [], "DEFAULT_PERMISSION_CLASSES": [],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"], "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "access.errors.exception_handler", "URL_FORMAT_OVERRIDE": None, "NUM_PROXIES": 0,
    "DEFAULT_THROTTLE_RATES": {"token": "1000/minute", "isapi": "1000/minute"}})
class Base(TestCase):
    def setUp(self):
        cache.clear()
        rates = mock.patch.object(SimpleRateThrottle, "THROTTLE_RATES", dict(HIGH_RATES))
        rates.start()
        self.addCleanup(rates.stop)
        self.entrance = Terminal.objects.create(slug="entrance", name="Entrance", base_url="http://10.8.2.2:8081",
                                              expected_serial="AB12345", username="gateway",
                                              password_enc=crypto.encrypt("term-secret"))
        self.exit_ = Terminal.objects.create(slug="exit", name="Exit", base_url="http://10.8.2.2:8082",
                                               expected_serial="CD67890", username="gateway",
                                               password_enc=crypto.encrypt("term-secret"))
        self.prog = Programmer.objects.create(login="acme")
        self.prog.terminals.add(self.entrance)
        self.password = self.prog.set_new_password()
        self.api = APIClient()

    def bearer(self, programmer=None, password=None):
        r = self.api.post("/token", {"login": (programmer or self.prog).login,
                                     "password": password or self.password}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access_token']}")
        return c

    def fake(self, **kw):
        f = FakeTerminal(**kw)
        p = mock.patch("access.isapi.requests.request", f)
        p.start()
        self.addCleanup(p.stop)
        return f


class TokenTests(Base):
    def test_token_and_wrong_or_blocked_login(self):
        self.assertEqual(self.api.post("/token", {"login": "acme", "password": "nope"}, format="json").status_code, 401)
        self.assertEqual(self.api.post("/token", {"login": "ghost", "password": "x"}, format="json").status_code, 401)
        r = self.api.post("/token", {"login": "acme", "password": self.password}, format="json")
        self.assertEqual((r.status_code, r.json()["token_type"], r.json()["expires_in"]), (200, "Bearer", 3600))
        self.assertNotIn(r.json()["access_token"], str(list(Token.objects.values_list("key_hash", flat=True))))
        self.prog.is_active = False
        self.prog.save()
        self.assertEqual(self.api.post("/token", {"login": "acme", "password": self.password},
                                       format="json").status_code, 401)

    def test_password_is_a_one_way_hash(self):
        self.assertTrue(self.prog.password_hash.startswith("argon2$"))
        self.assertNotIn(self.password, self.prog.password_hash)

    def test_no_token_bad_token_expired_token(self):
        self.fake()
        url = "/entrance/ISAPI/System/deviceInfo"
        self.assertEqual(self.api.get(url).status_code, 401)
        bad = APIClient()
        bad.credentials(HTTP_AUTHORIZATION="Bearer nope")
        self.assertEqual(bad.get(url).status_code, 401)
        c = self.bearer()
        Token.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(c.get(url).status_code, 401)


class ProxyTests(Base):
    def test_read_goes_through_with_the_terminals_own_login(self):
        f = self.fake()
        c = self.bearer()
        body = b'{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75}}'
        r = c.generic("POST", "/entrance/ISAPI/AccessControl/AcsEvent?format=json", body,
                      content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        call = f.calls[-1]
        self.assertEqual(call["url"], "http://10.8.2.2:8081/ISAPI/AccessControl/AcsEvent?format=json")
        self.assertEqual((call["user"], call["password"], call["data"]), ("gateway", "term-secret", body))
        self.assertIs(call["redirects"], False)
        self.assertEqual(f.paths(), ["/ISAPI/System/deviceInfo", "/ISAPI/AccessControl/AcsEvent?format=json"])
        log = ActionLog.objects.get()
        self.assertEqual((log.programmer, log.terminal, log.status), (self.prog, self.entrance, 200))

    def test_blocked_requests_never_reach_the_terminal(self):
        f = self.fake()
        c = self.bearer()
        for method, url in [
            ("PUT", "/entrance/ISAPI/AccessControl/RemoteControl/door/1"),        # door
            ("PUT", "/entrance/ISAPI/AccessControl/UserInfo/Delete?format=json"),  # hard delete
            ("PUT", "/entrance/ISAPI/System/reboot"),
            ("PUT", "/entrance/ISAPI/System/factoryReset"),
            ("PUT", "/entrance/ISAPI/Event/notification/httpHosts"),
            ("PUT", "/entrance/ISAPI/Security/users/1"),
            ("GET", "/entrance/ISAPI/AccessControl/UserInfo/Record"),             # right path, wrong method
        ]:
            r = c.generic(method, url, b"{}", content_type="application/json")
            self.assertEqual(r.status_code, 403, (method, url))
            self.assertIn("detail", r.json())
        self.assertEqual(f.calls, [])

    def test_odd_paths_are_not_found(self):
        f = self.fake()
        c = self.bearer()
        for url in ["/entrance/ISAPI/../ISAPI/System/reboot", "/entrance/ISAPI/System%2Freboot",
                    "/entrance/ISAPI//System/deviceInfo", "/nope/ISAPI/System/deviceInfo"]:
            self.assertIn(c.get(url).status_code, (403, 404), url)
        self.assertEqual(f.calls, [])

    def test_only_assigned_terminals(self):
        f = self.fake()
        r = self.bearer().get("/exit/ISAPI/System/deviceInfo")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(f.calls, [])

    def test_write_checks_the_serial_first(self):
        f = self.fake()
        c = self.bearer()
        r = c.generic("POST", "/entrance/ISAPI/AccessControl/UserInfo/Record?format=json",
                      b'{"UserInfo":{"employeeNo":"25","name":"Ali"}}', content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(f.paths(), ["/ISAPI/System/deviceInfo", "/ISAPI/AccessControl/UserInfo/Record?format=json"])
        # soft delete = Modify with Valid.enable=false; the serial check is cached now
        r = c.generic("PUT", "/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json",
                      b'{"UserInfo":{"employeeNo":"25","Valid":{"enable":false}}}', content_type="application/json")
        self.assertEqual((r.status_code, len(f.calls)), (200, 3))

    def test_wrong_device_behind_the_tunnel_gets_nothing_written(self):
        f = self.fake(serial_reply=b"<DeviceInfo><serialNumber>OTHER123</serialNumber></DeviceInfo>")
        c = self.bearer()
        r = c.generic("POST", "/entrance/ISAPI/AccessControl/UserInfo/Record?format=json",
                      b'{"UserInfo":{"employeeNo":"25"}}', content_type="application/json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 409)  # reads too
        self.assertEqual(f.paths(), ["/ISAPI/System/deviceInfo"] * 2)

    def test_read_only_programmer_cannot_write(self):
        f = self.fake()
        self.prog.read_only = True
        self.prog.save()
        c = self.bearer()
        r = c.generic("PUT", "/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json",
                      b'{"UserInfo":{"employeeNo":"25","Valid":{"enable":false}}}', content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.get("/entrance/ISAPI/System/deviceInfo").status_code, 200)
        self.assertEqual(f.paths(), ["/ISAPI/System/deviceInfo"] * 2)   # serial check + the read itself

    def test_terminal_rejects_our_login_then_we_stop_sending(self):
        f = self.fake(status=401)
        c = self.bearer()
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 502)
        self.entrance.refresh_from_db()
        self.assertIsNotNone(self.entrance.auth_failed_at)
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 503)
        self.assertEqual(len(f.calls), 2)                       # serial check + one try; then nothing more

    def test_tunnel_down(self):
        self.fake(fail=True)
        r = self.bearer().get("/entrance/ISAPI/System/deviceInfo")
        self.assertEqual(r.status_code, 504)
        self.assertIn("detail", r.json())

    def test_rate_limit(self):
        self.fake()
        c = self.bearer()
        with override_settings(REST_FRAMEWORK={
                "DEFAULT_AUTHENTICATION_CLASSES": [], "DEFAULT_PERMISSION_CLASSES": [],
                "UNAUTHENTICATED_USER": None, "EXCEPTION_HANDLER": "access.errors.exception_handler", "URL_FORMAT_OVERRIDE": None,
                "NUM_PROXIES": 0, "DEFAULT_THROTTLE_RATES": {"token": "10/minute", "isapi": "2/minute"}}):
            from access import views
            with mock.patch.object(views.IsapiThrottle, "THROTTLE_RATES", {**HIGH_RATES, "isapi": "2/minute"}):
                codes = [c.get("/entrance/ISAPI/System/deviceInfo").status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class AdminTests(Base):
    def setUp(self):
        super().setUp()
        self.admin_user = get_user_model().objects.create_superuser("boss", "b@x.uz", "boss-password-123")
        self.client.force_login(self.admin_user)

    def test_new_programmer_password_is_shown_once_and_only_as_a_hash_after(self):
        r = self.client.post("/admin/access/programmer/add/", {"login": "beta", "name": "Beta LLC",
                                                                "is_active": "on", "terminals": [self.entrance.pk]})
        self.assertEqual(r.status_code, 200)
        raw = r.context["password"]
        self.assertIn("no-store", r["Cache-Control"])
        beta = Programmer.objects.get(login="beta")
        self.assertTrue(beta.password_hash.startswith("argon2$"))
        page = self.client.get(f"/admin/access/programmer/{beta.pk}/change/").content.decode()
        self.assertNotIn(raw, page)
        self.assertNotIn(beta.password_hash, page)
        self.bearer(beta, raw)

    def test_new_password_action_ends_old_password_and_tokens(self):
        self.fake()
        c = self.bearer()
        r = self.client.post("/admin/access/programmer/", {"action": "new_password",
                                                            "_selected_action": [self.prog.pk]})
        new = r.context["password"]
        self.assertEqual(c.get("/entrance/ISAPI/System/deviceInfo").status_code, 401)
        self.assertEqual(self.api.post("/token", {"login": "acme", "password": self.password},
                                       format="json").status_code, 401)
        self.bearer(self.prog, new)

    def test_terminal_password_is_encrypted_and_never_shown(self):
        r = self.client.post("/admin/access/terminal/add/", {
            "slug": "back", "name": "Back door", "base_url": "http://10.8.2.2:8083", "expected_serial": "AB99999",
            "username": "gateway", "new_password": "very-secret-pass", "is_active": "on"})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        t = Terminal.objects.get(slug="back")
        self.assertNotIn("very-secret-pass", t.password_enc)
        self.assertEqual(crypto.decrypt(t.password_enc), "very-secret-pass")
        page = self.client.get(f"/admin/access/terminal/{t.pk}/change/").content.decode()
        self.assertNotIn("very-secret-pass", page)
        self.assertNotIn(t.password_enc, page)

    def test_only_tunnel_addresses_are_accepted(self):
        r = self.client.post("/admin/access/terminal/add/", {
            "slug": "evil", "name": "x", "base_url": "http://127.0.0.1:8000", "expected_serial": "1",
            "username": "u", "new_password": "p", "is_active": "on"})
        self.assertEqual(r.status_code, 200)                     # form error, not saved
        self.assertFalse(Terminal.objects.filter(slug="evil").exists())

    def test_new_password_clears_the_login_stop(self):
        Terminal.objects.filter(pk=self.entrance.pk).update(auth_failed_at=timezone.now())
        r = self.client.post(f"/admin/access/terminal/{self.entrance.pk}/change/", {
            "slug": "entrance", "name": "Entrance", "base_url": "http://10.8.2.2:8081", "expected_serial": "AB12345",
            "username": "gateway", "new_password": "fixed-pass", "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        self.entrance.refresh_from_db()
        self.assertIsNone(self.entrance.auth_failed_at)


class BodyRuleTests(Base):
    RECORD = "/entrance/ISAPI/AccessControl/UserInfo/Record?format=json"
    MODIFY = "/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json"

    def send(self, c, method, url, person):
        return c.generic(method, url, json.dumps({"UserInfo": person}).encode(), content_type="application/json")

    def test_dangerous_person_fields_are_refused(self):
        f = self.fake()
        c = self.bearer()
        base = {"employeeNo": "25", "name": "Ali"}
        for extra in [{"localUIRight": True}, {"password": "1234"}, {"userType": "visitor"}, {"doorRight": "1,2"},
                      {"RightPlan": [{"doorNo": 2, "planTemplateNo": "1"}]}, {"userLevel": "Employee"},
                      {"Valid": {"enable": "false"}}, {"Valid": {"enable": True, "extra": 1}},
                      {"Valid": {"beginTime": "tomorrow"}}, {"name": "x" * 65}, {"employeeNo": "../1"},
                      {"gender": "robot"}]:
            for method, url in [("POST", self.RECORD), ("PUT", self.MODIFY)]:
                r = self.send(c, method, url, {**base, **extra})
                self.assertEqual(r.status_code, 403, (extra, r.content))
                self.assertIn("Body not allowed", r.json()["detail"])
        for body, ctype in [(b'[{"UserInfo":{}}]', "application/json"), (b"not json", "application/json"),
                            (b'{"UserInfo":{"employeeNo":"25"},"x":1}', "application/json"),
                            (b'{"UserInfo":{"employeeNo":"25"}}', "text/plain")]:
            self.assertEqual(c.generic("POST", self.RECORD, body, content_type=ctype).status_code, 403, body)
        self.assertEqual(f.calls, [])

    def test_allowed_person_bodies_pass(self):
        f = self.fake()
        c = self.bearer()
        ok = {"employeeNo": "25", "name": "Ali", "userType": "normal", "gender": "male", "doorRight": "1",
              "RightPlan": [{"doorNo": 1, "planTemplateNo": "1"}],
              "Valid": {"enable": True, "beginTime": "2026-01-01T00:00:00", "endTime": "2036-12-31T23:59:59",
                        "timeType": "local"}}
        self.assertEqual(self.send(c, "POST", self.RECORD, ok).status_code, 200)
        self.assertEqual(self.send(c, "PUT", self.MODIFY, {"employeeNo": "25", "Valid": {"enable": False}}
                                   ).status_code, 200)
        self.assertEqual(len(f.calls), 3)

    def face_post(self, c, record, image=b"\xff\xd8\xff\xe0jpeg", ctype="image/jpeg", extra=None):
        upload = SimpleUploadedFile("face.jpg", image, content_type=ctype)
        data = {"FaceDataRecord": json.dumps(record), "img": upload, **(extra or {})}
        return c.post("/entrance/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json", data, format="multipart")

    def test_face_upload(self):
        f = self.fake()
        c = self.bearer()
        good = {"faceLibType": "blackFD", "FDID": "1", "FPID": "25"}
        r = self.face_post(c, good)
        self.assertEqual(r.status_code, 200, r.content)
        sent = f.calls[-1]
        self.assertTrue(sent["headers"]["Content-Type"].startswith("multipart/form-data; boundary="))
        self.assertIn(b"\xff\xd8\xff\xe0jpeg", sent["data"])
        bad = [({**good, "faceURL": "http://192.168.1.1/x.jpg"}, {}),        # terminal would fetch any URL
               ({**good, "FDID": "2"}, {}), ({**good, "faceLibType": "staticFD"}, {}),
               ({**good, "FPID": "../1"}, {}), (good, {"other": "1"})]
        for record, extra in bad:
            self.assertEqual(self.face_post(c, record, extra=extra).status_code, 403, (record, extra))
        self.assertEqual(self.face_post(c, good, ctype="image/png").status_code, 403)
        r = c.generic("POST", "/entrance/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json",
                      json.dumps({**good, "faceURL": "http://x/y.jpg"}).encode(), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(f.calls), 2)                       # only the good upload (+ serial check)

    def test_replacing_a_face_and_hard_delete_are_not_allowed(self):
        f = self.fake()
        c = self.bearer()
        for url in ["/entrance/ISAPI/Intelligent/FDLib/FDModify?format=json",
                    "/entrance/ISAPI/Intelligent/FDLib/FDSearch/Delete?format=json"]:
            self.assertEqual(c.generic("PUT", url, b"{}", content_type="application/json").status_code, 403)
        self.assertEqual(f.calls, [])

    def test_body_on_a_get_is_refused(self):
        f = self.fake()
        r = self.bearer().generic("GET", "/entrance/ISAPI/System/deviceInfo", b"x", content_type="text/plain")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(f.calls, [])


class QueryAndAnswerTests(Base):
    def test_only_format_json_query(self):
        f = self.fake()
        c = self.bearer()
        for q in ["?format=xml", "?format=json&x=1", "?security=1&iv=0", "?format=json&format=json", "?junk"]:
            self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count" + q).status_code, 403, q)
        self.assertEqual(f.calls, [])
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count?format=json").status_code, 200)

    def test_path_is_sent_in_its_canonical_spelling(self):
        f = self.fake()
        self.assertEqual(self.bearer().get("/entrance/ISAPI/accesscontrol/userinfo/COUNT").status_code, 200)
        self.assertEqual(f.paths()[-1], "/ISAPI/AccessControl/UserInfo/Count")

    def test_answer_content_type_is_made_safe(self):
        for theirs, ours in [("text/html", "application/octet-stream"), ("application/json; charset=UTF-8",
                             "application/json"), ("text/xml", "application/xml"), ("image/jpeg", "image/jpeg"),
                             ("image/svg+xml", "application/octet-stream")]:
            cache.clear()
            self.fake(content=b"<script>alert(1)</script>", ctype=theirs)
            r = self.bearer().get("/entrance/ISAPI/AccessControl/UserInfo/Count")
            self.assertEqual(r["Content-Type"], ours, theirs)
            self.assertEqual(r["X-Content-Type-Options"], "nosniff")
            self.assertIn("sandbox", r["Content-Security-Policy"])

    def test_too_large_answer(self):
        self.fake(content=b"x" * 2000)
        with override_settings(GATEWAY={**settings.GATEWAY, "MAX_RESPONSE_BYTES": 1000}):
            r = self.bearer().get("/entrance/ISAPI/AccessControl/UserInfo/Count")
        self.assertEqual(r.status_code, 502)
        self.assertIn("too large", r.json()["detail"])

    def test_serial_must_be_long_enough_and_change_rechecks(self):
        f = self.fake()
        c = self.bearer()
        Terminal.objects.filter(pk=self.entrance.pk).update(expected_serial="345")      # too short to trust
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 409)
        Terminal.objects.filter(pk=self.entrance.pk).update(expected_serial="AB12345")
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 200)
        self.assertEqual(c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code, 200)
        self.assertEqual(f.paths().count("/ISAPI/System/deviceInfo"), 2)                # cached after a match
        Terminal.objects.filter(pk=self.entrance.pk).update(base_url="http://10.8.3.2:8081")
        c.get("/entrance/ISAPI/AccessControl/UserInfo/Count")
        self.assertEqual(f.paths().count("/ISAPI/System/deviceInfo"), 3)                # new address: re-checked


class TokenRaceTests(Base):
    def test_token_from_before_a_reset_is_useless(self):
        self.fake()
        c = self.bearer()
        Programmer.objects.filter(pk=self.prog.pk).update(password_generation=F("password_generation") + 1)
        self.assertEqual(c.get("/entrance/ISAPI/System/deviceInfo").status_code, 401)

    def test_failed_logins_are_logged(self):
        self.api.post("/token", {"login": "acme", "password": "nope"}, format="json")
        log = ActionLog.objects.get(path="/token")
        self.assertEqual((log.status, log.programmer), (401, None))

    def test_odd_token_bodies(self):
        for body in [b"[]", b'"x"', b"null", b'{"login": ["a"], "password": {"x": 1}}']:
            r = self.api.generic("POST", "/token", body, content_type="application/json")
            self.assertEqual(r.status_code, 401, body)


class AdminIPTests(Base):
    def test_admin_is_hidden_from_other_addresses(self):
        with override_settings(GATEWAY={**settings.GATEWAY, "ADMIN_ALLOWED_IPS": ["203.0.113.7"]}):
            r = self.client.get("/admin/login/", REMOTE_ADDR="198.51.100.1")
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r["Content-Type"], "application/json")
            self.assertEqual(self.client.get("/admin/login/", REMOTE_ADDR="203.0.113.7").status_code, 200)
            # the programmer API is not affected
            self.assertEqual(self.client.post("/token", {}, content_type="application/json",
                                              REMOTE_ADDR="198.51.100.1").status_code, 401)


class TerminalAddressTests(TestCase):
    def test_only_site_tunnel_addresses(self):
        good = ["http://10.8.2.2:8081", "http://10.8.254.2:18081", "http://10.8.10.2:8082"]
        bad = ["http://10.8.0.1:8081", "http://10.0.0.5:80", "http://10.8.2.3:8081", "http://10.8.255.2:8081",
               "https://10.8.2.2:8081", "http://10.8.2.2:8081/x", "http://10.8.2.2", "http://127.0.0.1:8000",
               "http://10.8.2.2:8081\n", "http://10.8.02.2:8081"]
        for url in good:
            Terminal(slug="t", name="t", base_url=url, expected_serial="AB12345", username="u").full_clean()
        for url in bad:
            with self.assertRaises(ValidationError, msg=url):
                Terminal(slug="t", name="t", base_url=url, expected_serial="AB12345", username="u").full_clean()


class AdminPermissionTests(Base):
    def test_view_only_staff_cannot_make_a_new_password(self):
        staff = get_user_model().objects.create_user("viewer", password="viewer-pass-123", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_programmer"))
        self.client.force_login(staff)
        old_hash = self.prog.password_hash
        r = self.client.post("/admin/access/programmer/", {"action": "new_password",
                                                            "_selected_action": [self.prog.pk]})
        self.assertNotIn("password", r.context or {})
        self.prog.refresh_from_db()
        self.assertEqual(self.prog.password_hash, old_hash)

    def test_action_log_cannot_be_deleted(self):
        boss = get_user_model().objects.create_superuser("boss", "b@x.uz", "boss-password-123")
        self.client.force_login(boss)
        self.api.post("/token", {"login": "acme", "password": "nope"}, format="json")
        log = ActionLog.objects.get()
        self.assertEqual(self.client.post(f"/admin/access/actionlog/{log.pk}/delete/", {"post": "yes"}
                                          ).status_code, 403)
        self.assertTrue(ActionLog.objects.filter(pk=log.pk).exists())


class BruteForceTests(Base):
    def test_programmer_login_locks_after_repeated_failures(self):
        for _ in range(10):
            self.assertEqual(self.api.post("/token", {"login": "acme", "password": "nope"}, format="json").status_code, 401)
        r = self.api.post("/token", {"login": "acme", "password": self.password}, format="json")   # right password
        self.assertEqual(r.status_code, 429)
        self.assertIn("Too many failed logins", r.json()["detail"])
        cache.clear()                                       # lock over
        self.assertEqual(self.api.post("/token", {"login": "acme", "password": self.password},
                                       format="json").status_code, 200)

    def test_success_resets_the_login_counter(self):
        for _ in range(9):
            self.api.post("/token", {"login": "acme", "password": "nope"}, format="json")
        self.bearer()
        for _ in range(9):
            self.api.post("/token", {"login": "acme", "password": "nope"}, format="json")
        self.bearer()                                       # 9 + 9 failures, but never 10 in a row

    def test_one_ip_guessing_many_logins_is_locked(self):
        for i in range(30):
            self.api.post("/token", {"login": f"guess{i}", "password": "x"}, format="json")
        self.assertEqual(self.api.post("/token", {"login": "acme", "password": self.password},
                                       format="json").status_code, 429)

    def test_admin_login_locks_after_repeated_failures(self):
        get_user_model().objects.create_superuser("boss", "", "boss-password-123")
        for _ in range(5):
            self.assertEqual(self.client.post("/admin/login/", {"username": "boss", "password": "wrong"}).status_code, 200)
        r = self.client.post("/admin/login/", {"username": "boss", "password": "boss-password-123"})
        self.assertEqual(r.status_code, 429)
        cache.clear()
        r = self.client.post("/admin/login/", {"username": "boss", "password": "boss-password-123"})
        self.assertEqual(r.status_code, 302)


class WriteLimitTests(Base):
    def test_writes_are_limited_reads_are_not(self):
        f = self.fake()
        c = self.bearer()
        body = b'{"UserInfo":{"employeeNo":"25","Valid":{"enable":false}}}'
        url = "/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json"
        with mock.patch.object(SimpleRateThrottle, "THROTTLE_RATES", {**HIGH_RATES, "write_minute": "2/minute"}):
            codes = [c.generic("PUT", url, body, content_type="application/json").status_code for _ in range(3)]
            read = c.get("/entrance/ISAPI/AccessControl/UserInfo/Count").status_code
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(read, 200)
        self.assertEqual(sum(1 for x in f.paths() if "Modify" in x), 2)       # the third never left the gateway

    def test_daily_write_limit(self):
        self.fake()
        c = self.bearer()
        body = b'{"UserInfo":{"employeeNo":"25","Valid":{"enable":true}}}'
        url = "/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json"
        with mock.patch.object(SimpleRateThrottle, "THROTTLE_RATES", {**HIGH_RATES, "write_day": "1/day"}):
            codes = [c.generic("PUT", url, body, content_type="application/json").status_code for _ in range(2)]
        self.assertEqual(codes, [200, 429])


class AdminSessionTests(Base):
    def test_admin_cookies_are_strict(self):
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Strict")
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 2 * 3600)


class AdminCsrfTests(Base):
    def test_admin_save_works_with_a_browser_style_csrf_check(self):
        """Regression: Referrer-Policy no-referrer made browsers send Origin: null and every admin save failed."""
        from django.test import Client
        self.assertNotEqual(settings.SECURE_REFERRER_POLICY, "no-referrer")
        boss = get_user_model().objects.create_superuser("boss", "", "boss-password-123")
        c = Client(enforce_csrf_checks=True)
        c.force_login(boss)
        page = c.get("/admin/access/programmer/add/")
        token = page.context["csrf_token"]
        r = c.post("/admin/access/programmer/add/", {"csrfmiddlewaretoken": str(token), "login": "csrfcheck",
                                                     "name": "x", "is_active": "on"},
                   HTTP_ORIGIN="http://testserver")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Programmer.objects.filter(login="csrfcheck").exists())


class TerminalUrlNameTests(Base):
    def test_capitals_in_the_url_still_find_the_terminal(self):
        f = self.fake()
        self.assertEqual(self.bearer().get("/Entrance/ISAPI/System/deviceInfo").status_code, 200)
        self.assertEqual(len(f.calls), 2)

    def test_admin_lowers_typed_capitals_and_refuses_odd_names(self):
        boss = get_user_model().objects.create_superuser("boss", "", "boss-password-123")
        self.client.force_login(boss)
        form = {"name": "Back", "base_url": "http://10.8.2.2:8083", "expected_serial": "AB99999",
                "username": "admin", "new_password": "p", "is_active": "on"}
        r = self.client.post("/admin/access/terminal/add/", {**form, "slug": "Kirish"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Terminal.objects.filter(slug="kirish").exists())
        for bad in ["kir ish", "kirish!", "-kirish", "кириш"]:
            r = self.client.post("/admin/access/terminal/add/", {**form, "slug": bad})
            self.assertEqual(r.status_code, 200, bad)          # form error, not saved
        self.assertEqual(Terminal.objects.filter(name="Back").count(), 1)


class PictureTests(Base):
    PIC = "/LOCALS/pic/acsLinkCap/202612_00/08_011749_30075_0.jpeg@WEB000000000011"

    def test_event_snapshot_comes_back_as_jpeg(self):
        f = self.fake(content=b"\xff\xd8\xff\xe0jpeg", ctype="image/jpeg")
        c = self.bearer()
        r = c.get("/entrance" + self.PIC)
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"), r.content)
        self.assertEqual(f.calls[-1]["url"], "http://10.8.2.2:8081" + self.PIC)
        self.assertEqual(f.calls[-1]["method"], "GET")
        self.assertEqual(ActionLog.objects.last().path, self.PIC)

    def test_read_only_login_may_fetch_pictures(self):
        self.fake(content=b"\xff\xd8jpeg", ctype="image/jpeg")
        Programmer.objects.filter(pk=self.prog.pk).update(read_only=True)
        self.assertEqual(self.bearer().get("/entrance" + self.PIC).status_code, 200)

    def test_only_picture_files_by_get_and_only_assigned_terminals(self):
        f = self.fake(content=b"\xff\xd8jpeg", ctype="image/jpeg")
        c = self.bearer()
        bad = [
            ("get", "/entrance/LOCALS/pic/a/../../../ISAPI/System/reboot.jpeg"),
            ("get", "/entrance/LOCALS/pic/a/b.png"),
            ("get", "/entrance/LOCALS/pic/a/b.jpeg@WEB12x"),
            ("get", "/entrance/LOCALS/pic/a/b.jpeg@WEB1?format=json"),
            ("get", "/entrance/LOCALS/pic/a.b/c.jpeg"),
            ("get", "/entrance/LOCALS/pic/a//b.jpeg"),
            ("get", "/entrance/LOCALS/config/a.jpeg"),
            ("post", "/entrance" + self.PIC),
            ("put", "/entrance" + self.PIC),
        ]
        for method, url in bad:
            r = getattr(c, method)(url)
            self.assertIn(r.status_code, (403, 404, 405), f"{method} {url} -> {r.status_code}")
        self.assertEqual(c.get("/exit" + self.PIC).status_code, 404)     # not assigned to this login
        self.assertEqual(f.calls, [])                                    # nothing reached a terminal

    def test_picture_answer_type_is_still_made_safe(self):
        self.fake(content=b"<html>x</html>", ctype="text/html")
        r = self.bearer().get("/entrance" + self.PIC)
        self.assertEqual(r["Content-Type"], "application/octet-stream")
