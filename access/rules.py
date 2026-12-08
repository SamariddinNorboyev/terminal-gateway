"""
Which ISAPI requests may pass, and what their bodies may contain. Everything not listed is refused (403) before it
reaches a terminal.

- Read rules work for every programmer; write rules only for programmers that are not read-only.
- Never forwarded: doors (RemoteControl/door), device settings (network, time, HTTP hosts, accounts), reboot,
  factory reset, firmware, hard delete (UserInfo/Delete, FDSearch/Delete), replacing an existing face (FDModify).
- Write bodies are checked field by field. A person can't be given the device's local admin menu (localUIRight),
  a PIN (password), a user level or a non-"normal" type, or rights to doors other than door 1. A face can only be
  an uploaded image (no faceURL — the terminal would fetch any URL on the site's network).
- Only the query string `format=json` (or none) is accepted.
"""
import json
import re

READ = "read"
WRITE = "write"


class BodyRejected(Exception):
    """The request body asks for something not allowed. str(e) is a short reason for the programmer."""


# --- body checks for writes ---------------------------------------------------------------------------------

_EMPLOYEE_NO = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}([+-]\d{2}:\d{2})?$")
_PERSON_KEYS = {"employeeNo", "name", "userType", "Valid", "gender", "doorRight", "RightPlan"}
_VALID_KEYS = {"enable", "beginTime", "endTime", "timeType"}


def _json_object(body, content_type):
    if not (content_type or "").split(";")[0].strip().lower() == "application/json":
        raise BodyRejected("Send the body as application/json.")
    try:
        data = json.loads(body or b"null")
    except (ValueError, UnicodeDecodeError):
        raise BodyRejected("The body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise BodyRejected("The body must be a JSON object.")
    return data


def _check_person(body, content_type):
    data = _json_object(body, content_type)
    if set(data) != {"UserInfo"} or not isinstance(data["UserInfo"], dict):
        raise BodyRejected('The body must be {"UserInfo": {...}}.')
    person = data["UserInfo"]
    extra = set(person) - _PERSON_KEYS
    if extra:
        raise BodyRejected(f"Fields not allowed: {', '.join(sorted(extra))}. Allowed: {', '.join(sorted(_PERSON_KEYS))}.")
    if not isinstance(person.get("employeeNo"), str) or not _EMPLOYEE_NO.match(person["employeeNo"]):
        raise BodyRejected("employeeNo is required: 1-32 letters, digits, _ or -.")
    if "name" in person and (not isinstance(person["name"], str) or len(person["name"]) > 64):
        raise BodyRejected("name must be text, at most 64 characters.")
    if "userType" in person and person["userType"] != "normal":
        raise BodyRejected('userType may only be "normal".')
    if "gender" in person and person["gender"] not in ("male", "female", "unknown"):
        raise BodyRejected('gender may be "male", "female" or "unknown".')
    if "doorRight" in person and person["doorRight"] != "1":
        raise BodyRejected('doorRight may only be "1".')
    if "RightPlan" in person and person["RightPlan"] != [{"doorNo": 1, "planTemplateNo": "1"}]:
        raise BodyRejected('RightPlan may only be [{"doorNo": 1, "planTemplateNo": "1"}].')
    if "Valid" in person:
        valid = person["Valid"]
        if not isinstance(valid, dict) or set(valid) - _VALID_KEYS:
            raise BodyRejected(f"Valid may contain only: {', '.join(sorted(_VALID_KEYS))}.")
        if "enable" in valid and not isinstance(valid["enable"], bool):
            raise BodyRejected("Valid.enable must be true or false.")
        for k in ("beginTime", "endTime"):
            if k in valid and not (isinstance(valid[k], str) and _DATETIME.match(valid[k])):
                raise BodyRejected(f"Valid.{k} must look like 2026-01-01T00:00:00.")
        if "timeType" in valid and valid["timeType"] not in ("local", "UTC"):
            raise BodyRejected('Valid.timeType may be "local" or "UTC".')


def _check_face(body, content_type, form, files):
    """multipart: one JSON field `FaceDataRecord` {faceLibType: blackFD, FDID: "1", FPID} + one image file."""
    if not (content_type or "").lower().startswith("multipart/form-data"):
        raise BodyRejected("Send the face as multipart/form-data: a FaceDataRecord field and one image file.")
    if set(form.keys()) != {"FaceDataRecord"} or len(form.getlist("FaceDataRecord")) != 1:
        raise BodyRejected("The form must have exactly one field: FaceDataRecord (plus the image file).")
    if len(files) != 1 or sum(len(files.getlist(k)) for k in files) != 1:
        raise BodyRejected("Attach exactly one image file.")
    image = next(iter(files.values()))
    if (image.content_type or "").lower() not in ("image/jpeg", "image/jpg"):
        raise BodyRejected("The image must be JPEG (image/jpeg).")
    try:
        record = json.loads(form["FaceDataRecord"])
    except ValueError:
        raise BodyRejected("FaceDataRecord is not valid JSON.") from None
    if not isinstance(record, dict) or set(record) != {"faceLibType", "FDID", "FPID"}:
        raise BodyRejected('FaceDataRecord must be exactly {"faceLibType": "blackFD", "FDID": "1", "FPID": "<employeeNo>"}.')
    if record["faceLibType"] != "blackFD" or record["FDID"] != "1":
        raise BodyRejected('faceLibType must be "blackFD" and FDID must be "1".')
    if not isinstance(record["FPID"], str) or not _EMPLOYEE_NO.match(record["FPID"]):
        raise BodyRejected("FPID must be the person's employeeNo.")


def _check_json_object(body, content_type):
    """Reads that take a JSON search condition: any JSON object (they change nothing)."""
    _json_object(body, content_type)


# --- the list -----------------------------------------------------------------------------------------------

# (HTTP method, ISAPI path, kind, body check or None)
RULES = [
    ("GET", "/ISAPI/System/deviceInfo", READ, None),
    ("GET", "/ISAPI/System/time", READ, None),
    ("GET", "/ISAPI/AccessControl/UserInfo/capabilities", READ, None),
    ("GET", "/ISAPI/AccessControl/UserInfo/Count", READ, None),
    ("POST", "/ISAPI/AccessControl/UserInfo/Search", READ, _check_json_object),
    ("GET", "/ISAPI/AccessControl/AcsEvent/capabilities", READ, None),
    ("POST", "/ISAPI/AccessControl/AcsEvent", READ, _check_json_object),
    ("GET", "/ISAPI/AccessControl/AcsEventTotalNum", READ, None),
    ("POST", "/ISAPI/AccessControl/AcsEventTotalNum", READ, _check_json_object),
    ("GET", "/ISAPI/Intelligent/FDLib/capabilities", READ, None),
    ("POST", "/ISAPI/Intelligent/FDLib/FDSearch", READ, _check_json_object),
    ("POST", "/ISAPI/AccessControl/UserInfo/Record", WRITE, _check_person),    # add a person
    ("PUT", "/ISAPI/AccessControl/UserInfo/Modify", WRITE, _check_person),     # change, or disable (soft delete)
    ("POST", "/ISAPI/Intelligent/FDLib/FaceDataRecord", WRITE, _check_face),   # add a face photo
]

_INDEX = {(m, p.lower()): (p, kind, check) for m, p, kind, check in RULES}
_SAFE_PATH = re.compile(r"^/ISAPI(/[A-Za-z0-9_]+)+$")
_ALLOWED_QUERIES = {"", "format=json"}
_FACE_CHECKS = {_check_face}


class Rule:
    def __init__(self, path, kind, check):
        self.path, self.kind, self.check = path, kind, check

    @property
    def needs_form(self):
        return self.check in _FACE_CHECKS

    def check_body(self, body, content_type, form=None, files=None):
        """Raises BodyRejected if the body isn't allowed."""
        if self.check is None:
            if body:
                raise BodyRejected("This request takes no body.")
        elif self.needs_form:
            self.check(body, content_type, form, files)
        else:
            self.check(body, content_type)


# Event snapshots and stored face photos: the terminal returns their path (pictureURL / faceURL) as
# http://<terminal>/LOCALS/pic/<folders>/<file>.jpeg@WEB<number>. Read-only GET, JPEG files only, no query.
_PICTURE = re.compile(r"^/LOCALS/pic(/[A-Za-z0-9_]{1,64}){1,6}\.jpe?g(@WEB[0-9]{1,20})?$")


def find(method, path, query=""):
    """The Rule for (method, path, query), or None. Paths with '..', '%', '//' etc. never match. The rule's path
    is the canonical spelling, forwarded instead of the caller's."""
    if method.upper() == "GET" and query == "" and _PICTURE.match(path):
        return Rule(path, READ, None)
    if not _SAFE_PATH.match(path) or query not in _ALLOWED_QUERIES:
        return None
    hit = _INDEX.get((method.upper(), path.lower()))
    return Rule(*hit) if hit else None
