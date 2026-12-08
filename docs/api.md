# API for programmers

You send ordinary HTTPS requests; the gateway carries them through an encrypted tunnel to the workshop's
Hikvision face terminal and returns the terminal's answer unchanged. You never need the terminal's password,
a VPN, or to be on the workshop's network.

Base URL: `https://terminal.example.com` (your administrator gives you the real one).
O'zbekcha: [api.uz.md](api.uz.md).

## 1. Get a token

```http
POST /token
Content-Type: application/json

{"login": "<login>", "password": "<password>"}
```

```json
{"access_token": "q3Y…", "token_type": "Bearer", "expires_in": 3600}
```

The token lasts **1 hour**. Send it with every request:

```
Authorization: Bearer <access_token>
```

Your administrator gives you the login and password. The password is shown to them only once; if it's lost they
create a new one, and the old password and all tokens stop working at once.

## 2. Send ISAPI requests

URL: `https://terminal.example.com/<terminal>/ISAPI/...` — `<terminal>` is the name your administrator gave
(e.g. `entrance`, `exit`). Body and `?format=json` exactly as in Hikvision's ISAPI documentation. **Don't send
the terminal's login** — the gateway adds it.

### Allowed requests

| Method | Path | For |
|---|---|---|
| GET | `/ISAPI/System/deviceInfo` | Model, serial, firmware |
| GET | `/ISAPI/System/time` | Terminal clock |
| GET | `/ISAPI/AccessControl/UserInfo/capabilities` | What this firmware supports |
| GET | `/ISAPI/AccessControl/UserInfo/Count` | Number of persons |
| POST | `/ISAPI/AccessControl/UserInfo/Search` | List persons |
| GET | `/ISAPI/AccessControl/AcsEvent/capabilities` | Event search capabilities |
| POST | `/ISAPI/AccessControl/AcsEvent` | **Check-in events** from the terminal's own log |
| GET/POST | `/ISAPI/AccessControl/AcsEventTotalNum` | Number of events |
| GET | `/ISAPI/Intelligent/FDLib/capabilities` | Face library capabilities |
| POST | `/ISAPI/Intelligent/FDLib/FDSearch` | Search face records |
| GET | `/LOCALS/pic/...` — the path from an event's `pictureURL` or a face's `faceURL` (without `http://<ip>`) | **Event snapshot / face photo** (JPEG) |
| POST | `/ISAPI/AccessControl/UserInfo/Record` | **Add a person** ✏️ |
| PUT | `/ISAPI/AccessControl/UserInfo/Modify` | **Change / disable a person** ✏️ |
| POST | `/ISAPI/Intelligent/FDLib/FaceDataRecord` | **Add a face photo** ✏️ |

✏️ = write; refused for read-only logins. Anything else — doors, settings, accounts, reboot, reset, firmware,
deleting a person, replacing a face — is refused with **403** and never reaches the terminal.

### What the gateway checks

- **Query string:** only `?format=json` (or none).
- **Requests without a body** (the GETs) must not send one.
- **Searches** (`UserInfo/Search`, `AcsEvent`, `AcsEventTotalNum`, `FDSearch`): a JSON object, `Content-Type:
  application/json`.
- **Add / change a person:** exactly `{"UserInfo": {...}}` with only these fields:

  | Field | Allowed |
  |---|---|
  | `employeeNo` | required; 1–32 letters, digits, `_` or `-` |
  | `name` | text, up to 64 characters |
  | `userType` | `"normal"` |
  | `gender` | `"male"`, `"female"`, `"unknown"` |
  | `doorRight` | `"1"` |
  | `RightPlan` | `[{"doorNo": 1, "planTemplateNo": "1"}]` |
  | `Valid` | `enable` (true/false), `beginTime`, `endTime` (`2026-01-01T00:00:00`, optional `+05:00`), `timeType` (`"local"`/`"UTC"`) |

  Anything else (a PIN `password`, `localUIRight`, other doors, ...) is refused.
- **Face photo:** `multipart/form-data` with exactly one field `FaceDataRecord` =
  `{"faceLibType": "blackFD", "FDID": "1", "FPID": "<employeeNo>"}` and exactly one **JPEG** file. `faceURL` is
  not accepted. A face can be added, not replaced: to change it, ask your administrator.
- **Before every request** the gateway confirms (cached for a few minutes) that the device behind the tunnel has the
  expected serial number.
- Answers come back with the terminal's status code and body; the content type is `application/json`,
  `application/xml`, `image/jpeg` or `application/octet-stream`. Answers over 20 MB are refused.

### "Deleting" a person = disabling

Hard delete is not available. The person stays on the terminal but can't get in; their history stays:

```http
PUT /entrance/ISAPI/AccessControl/UserInfo/Modify?format=json
Authorization: Bearer <token>
Content-Type: application/json

{"UserInfo": {"employeeNo": "25", "Valid": {"enable": false,
  "beginTime": "2026-01-01T00:00:00", "endTime": "2037-12-31T23:59:59"}}}
```

Re-enable with `"enable": true`. Send it to each terminal (entrance and exit) separately.

### Examples

**Today's check-ins (paged):**

```bash
B=https://terminal.example.com
T=$(curl -s -X POST $B/token -H "Content-Type: application/json" \
     -d '{"login":"<LOGIN>","password":"<PASSWORD>"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s -X POST "$B/entrance/ISAPI/AccessControl/AcsEvent?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

If `responseStatusStrg` is `"MORE"`, ask again with a larger `searchResultPosition`.

**Add a person:**

```bash
curl -s -X POST "$B/entrance/ISAPI/AccessControl/UserInfo/Record?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Ali","userType":"normal",
       "Valid":{"enable":true,"beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"},
       "doorRight":"1","RightPlan":[{"doorNo":1,"planTemplateNo":"1"}]}}'
```

**Face photo (multipart):**

```bash
curl -s -X POST "$B/entrance/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json" \
  -H "Authorization: Bearer $T" \
  -F 'FaceDataRecord={"faceLibType":"blackFD","FDID":"1","FPID":"25"};type=application/json' \
  -F 'img=@ali.jpg;type=image/jpeg'
```

Exact fields depend on the terminal's firmware — the `capabilities` requests show them.

**Python:**

```python
import requests

B = "https://terminal.example.com"
token = requests.post(f"{B}/token", json={"login": "<LOGIN>", "password": "<PASSWORD>"}).json()["access_token"]
h = {"Authorization": f"Bearer {token}"}

r = requests.post(f"{B}/entrance/ISAPI/AccessControl/AcsEvent", params={"format": "json"}, headers=h, json={
    "AcsEventCond": {"searchID": "1", "searchResultPosition": 0, "maxResults": 30, "major": 5, "minor": 75}})
print(r.status_code, r.json())
```

### Pictures

Events and face records give a picture address on the terminal's own network, e.g.
`"pictureURL": "http://192.168.1.50/LOCALS/pic/acsLinkCap/202612_00/08_011749_30075_0.jpeg@WEB000000000011"`.
Drop `http://<ip>` and ask the gateway for the rest — GET only, read-only logins may too:

```bash
curl -s "$B/entrance/LOCALS/pic/acsLinkCap/202612_00/08_011749_30075_0.jpeg@WEB000000000011" \
  -H "Authorization: Bearer $T" -o snapshot.jpeg
```

## 3. Errors

Gateway errors are `{"detail": "<sentence>"}`. The terminal's own answers (ISAPI `statusCode`, `subStatusCode`)
come back unchanged.

| Code | Meaning |
|---|---|
| 401 | No token, wrong token, or expired — get a new one |
| 400 | The body could not be read (broken multipart) |
| 403 | Request not on the allowed list, a body field not allowed (the reason is in `detail`), or your login is read-only |
| 404 | No such terminal, or it isn't assigned to you |
| 409 | The device behind the tunnel isn't the expected terminal — nothing was written |
| 429 | Too many requests (token: 10/min, ISAPI: 120/min, writes: 30/min and 500/day by default), or too many failed logins (locked for 15 minutes) — wait |
| 502 / 503 | The terminal rejected the gateway's login, or its answer was too large — tell your administrator |
| 504 | Terminal unreachable (tunnel or workshop computer offline) — try again later |

Terminals keep their event log in their own memory, so nothing is lost while the link is down — read it with
`AcsEvent` once it's back.
