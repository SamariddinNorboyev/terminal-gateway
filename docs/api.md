# Terminal gateway — API for programmers

O'zbekcha: [api.uz.md](api.uz.md)

The gateway lets you work with a site's Hikvision face terminals from anywhere, over ordinary HTTPS. You log in,
get a token, and send **Hikvision's own ISAPI requests** to the gateway. It checks each request, carries it through
an encrypted tunnel to the terminal, and gives you the terminal's answer unchanged.

You **don't** need the terminal's password, a VPN, or to be on the site's network.

---

## Contents

1. [Quick start (3 commands)](#1-quick-start)
2. [The basics](#2-the-basics) — address, terminal names, headers, JSON, times, paging
3. [Log in: get a token](#3-log-in-get-a-token)
4. [All requests](#4-all-requests) — every allowed request, with body, answer and example
   - Reads: [device info](#41-device-info) · [clock](#42-terminal-clock) · [person capabilities](#43-person-capabilities) · [count persons](#44-count-persons) · [list persons](#45-list-persons) · [event capabilities](#46-event-capabilities) · [**events**](#47-events-check-ins) · [count events](#48-count-events) · [face capabilities](#49-face-library-capabilities) · [list faces](#410-list-faces) · [**pictures**](#411-pictures-event-snapshots-and-face-photos)
   - Writes ✏️: [add a person](#412-add-a-person-) · [change / disable a person](#413-change-or-disable-a-person-) · [add a face](#414-add-a-face-photo-)
   - [What is never allowed](#415-what-is-never-allowed)
5. [Recipes](#5-recipes) — new check-ins every minute, a day's attendance, a new employee, someone who left, all faces
6. [Errors and limits](#6-errors-and-limits)
7. [Good to know](#7-good-to-know)

---

## 1. Quick start

```bash
B=https://terminal.example.com          # the gateway address your administrator gives you

# 1. log in (token lasts 1 hour)
T=$(curl -s -X POST $B/token -H "Content-Type: application/json" \
     -d '{"login":"<LOGIN>","password":"<PASSWORD>"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. is the terminal there?
curl -s $B/entrance/ISAPI/System/deviceInfo -H "Authorization: Bearer $T"

# 3. today's face check-ins
curl -s -X POST "$B/entrance/ISAPI/AccessControl/AcsEvent?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

---

## 2. The basics

| | |
|---|---|
| **Address** | `https://<gateway>/<terminal>/<terminal path>` — e.g. `https://terminal.example.com/entrance/ISAPI/System/deviceInfo` |
| **`<terminal>`** | The terminal's name in the gateway, given by your administrator (e.g. `entrance`, `exit`). You can use only the terminals assigned to your login. |
| **Token** | Every request needs `Authorization: Bearer <token>` (see [section 3](#3-log-in-get-a-token)). |
| **Terminal login** | Never send it. The gateway logs in to the terminal itself. |
| **JSON or XML** | Add `?format=json` to get and send JSON. Without it most terminal answers are XML. `?format=json` is the **only** query string accepted. |
| **Body** | Requests with a body send `Content-Type: application/json` (faces: `multipart/form-data`). GET requests send no body. |
| **Times** | `YYYY-MM-DDThh:mm:ss+05:00` — always add the time zone. |
| **Paging** | Lists come in pages. Set `searchResultPosition` (0, 30, 60, …) and `maxResults` (30). The answer says `"responseStatusStrg": "MORE"` while more is left, `"OK"` when that was the last page. Keep the same `searchID` while paging one search. |
| **Each terminal is separate** | Entrance and exit each keep their own persons, faces and events. Read both; write to both. |
| **Read-only logins** | Can use every read (sections 4.1–4.11). Writes (✏️) are refused with 403. |

The examples below use `entrance`; use your own terminal names. Answers are shortened examples — the exact fields
depend on the terminal's firmware.

---

## 3. Log in: get a token

```http
POST /token
Content-Type: application/json

{"login": "<login>", "password": "<password>"}
```

Answer `200`:

```json
{"access_token": "q3Y…", "token_type": "Bearer", "expires_in": 3600}
```

- The token works for **1 hour** (`expires_in` seconds). Then log in again. A good client logs in again when it gets
  a `401` and repeats the request once.
- Wrong login or password: `401`. After 10 wrong passwords the login is locked for 15 minutes (also from the right
  password) — see [section 6](#6-errors-and-limits).
- Your administrator creates your login and password. The password is shown to them only once; if it's lost they make
  a new one, and the old password and every token stop working at once.

Python:

```python
import requests

B = "https://terminal.example.com"
token = requests.post(f"{B}/token", json={"login": "<LOGIN>", "password": "<PASSWORD>"}).json()["access_token"]
H = {"Authorization": f"Bearer {token}"}
```

---

## 4. All requests

| # | Method | Path (after `/<terminal>`) | What for | Kind |
|---|---|---|---|---|
| 4.1 | GET | `/ISAPI/System/deviceInfo` | Model, serial number, firmware | read |
| 4.2 | GET | `/ISAPI/System/time` | Terminal clock and time zone | read |
| 4.3 | GET | `/ISAPI/AccessControl/UserInfo/capabilities` | Which person fields this firmware supports | read |
| 4.4 | GET | `/ISAPI/AccessControl/UserInfo/Count` | How many persons | read |
| 4.5 | POST | `/ISAPI/AccessControl/UserInfo/Search` | List persons | read |
| 4.6 | GET | `/ISAPI/AccessControl/AcsEvent/capabilities` | Which event filters this firmware supports | read |
| 4.7 | POST | `/ISAPI/AccessControl/AcsEvent` | **Events: who came in, when** | read |
| 4.8 | GET / POST | `/ISAPI/AccessControl/AcsEventTotalNum` | How many events | read |
| 4.9 | GET | `/ISAPI/Intelligent/FDLib/capabilities` | Face library capabilities | read |
| 4.10 | POST | `/ISAPI/Intelligent/FDLib/FDSearch` | List faces (with photo paths) | read |
| 4.11 | GET | `/LOCALS/pic/…` | **Event snapshot or face photo (JPEG)** | read |
| 4.12 | POST | `/ISAPI/AccessControl/UserInfo/Record` | Add a person | ✏️ write |
| 4.13 | PUT | `/ISAPI/AccessControl/UserInfo/Modify` | Change or disable a person | ✏️ write |
| 4.14 | POST | `/ISAPI/Intelligent/FDLib/FaceDataRecord` | Add a face photo | ✏️ write |

Anything else is refused with `403` and never reaches the terminal.

### 4.1 Device info

`GET /<terminal>/ISAPI/System/deviceInfo` — no body. Answer in XML.

```bash
curl -s $B/entrance/ISAPI/System/deviceInfo -H "Authorization: Bearer $T"
```

```xml
<DeviceInfo version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">
  <deviceName>Access Controller</deviceName>
  <model>DS-K1T343MFWX</model>
  <serialNumber>DS-K1T343MFWX20250101V043800ENAB1234567</serialNumber>
  <macAddress>00:11:22:33:44:55</macAddress>
  <firmwareVersion>V4.38.0</firmwareVersion>
</DeviceInfo>
```

Use it as a "ping": if this answers, the terminal is reachable.

### 4.2 Terminal clock

`GET /<terminal>/ISAPI/System/time` — no body. Answer in XML.

```bash
curl -s $B/entrance/ISAPI/System/time -H "Authorization: Bearer $T"
```

```xml
<Time>
  <timeMode>NTP</timeMode>
  <localTime>2026-01-15T08:00:00+05:00</localTime>
  <timeZone>CST-5:00:00</timeZone>
</Time>
```

Event times come from this clock. If it's wrong, tell your administrator — the gateway can't change it.

### 4.3 Person capabilities

`GET /<terminal>/ISAPI/AccessControl/UserInfo/capabilities?format=json` — no body.

Shows which person fields and limits this firmware supports (e.g. the longest `name`, how many persons fit).
Read it once when you start building.

### 4.4 Count persons

`GET /<terminal>/ISAPI/AccessControl/UserInfo/Count?format=json` — no body.

```bash
curl -s "$B/entrance/ISAPI/AccessControl/UserInfo/Count?format=json" -H "Authorization: Bearer $T"
```

```json
{"UserInfoCount": {"userNumber": 152, "bindFaceUserNumber": 150}}
```

`userNumber` = persons, `bindFaceUserNumber` = persons with a face.

### 4.5 List persons

`POST /<terminal>/ISAPI/AccessControl/UserInfo/Search?format=json`

Body:

| Field | Required | Meaning |
|---|---|---|
| `UserInfoSearchCond.searchID` | yes | Any text, e.g. `"1"`. Keep it while paging. |
| `UserInfoSearchCond.searchResultPosition` | yes | Where to start: 0, then 30, 60, … |
| `UserInfoSearchCond.maxResults` | yes | Page size, e.g. 30 (the terminal may return fewer) |
| `UserInfoSearchCond.EmployeeNoList` | no | Only these persons: `[{"employeeNo": "25"}]` |

```bash
curl -s -X POST "$B/entrance/ISAPI/AccessControl/UserInfo/Search?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfoSearchCond":{"searchID":"1","searchResultPosition":0,"maxResults":30}}'
```

```json
{"UserInfoSearch": {
  "searchID": "1", "responseStatusStrg": "MORE", "numOfMatches": 30, "totalMatches": 152,
  "UserInfo": [
    {"employeeNo": "25", "name": "Ali Valiyev", "userType": "normal", "gender": "male",
     "Valid": {"enable": true, "beginTime": "2026-01-01T00:00:00", "endTime": "2037-12-31T23:59:59"},
     "doorRight": "1", "numOfFace": 1}
  ]}}
```

`employeeNo` is the person's ID on the terminal — the same value appears in events (`employeeNoString`) and faces
(`FPID`). `Valid.enable: false` means the person is disabled (can't get in).

### 4.6 Event capabilities

`GET /<terminal>/ISAPI/AccessControl/AcsEvent/capabilities?format=json` — no body.

Shows which filters [4.7](#47-events-check-ins) accepts on this firmware (e.g. `employeeNoString`,
`timeReverseOrder`, `beginSerialNo`) and the largest page.

### 4.7 Events (check-ins)

`POST /<terminal>/ISAPI/AccessControl/AcsEvent?format=json`

The terminal keeps its own event log. This reads it: who was recognised, when, and the snapshot taken.

Body:

| Field | Required | Meaning |
|---|---|---|
| `AcsEventCond.searchID` | yes | Any text, e.g. `"1"`. Keep it while paging. |
| `AcsEventCond.searchResultPosition` | yes | Where to start: 0, then 30, 60, … |
| `AcsEventCond.maxResults` | yes | Page size, e.g. 30 (the terminal may return fewer) |
| `AcsEventCond.major` | yes | Event group. `5` = access events. |
| `AcsEventCond.minor` | yes | Event type. `75` = **face recognised, access granted**. `76` = face not recognised. |
| `AcsEventCond.startTime` / `endTime` | no | Time window, e.g. `2026-01-15T00:00:00+05:00` |
| `AcsEventCond.employeeNoString` | no | Only this person's events (if [4.6](#46-event-capabilities) lists it) |
| `AcsEventCond.timeReverseOrder` | no | `true` = newest first (if [4.6](#46-event-capabilities) lists it) |

```bash
curl -s -X POST "$B/entrance/ISAPI/AccessControl/AcsEvent?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

```json
{"AcsEvent": {
  "searchID": "1", "responseStatusStrg": "MORE", "numOfMatches": 30, "totalMatches": 84,
  "InfoList": [
    {"major": 5, "minor": 75, "time": "2026-01-15T08:01:12+05:00",
     "employeeNoString": "25", "name": "Ali Valiyev", "userType": "normal",
     "currentVerifyMode": "face", "serialNo": 1234,
     "pictureURL": "http://192.168.1.50/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123"}
  ]}}
```

| Answer field | Meaning |
|---|---|
| `time` | When it happened (terminal clock) |
| `employeeNoString`, `name` | Who |
| `serialNo` | The event's number in the terminal's log — use it to skip events you already have |
| `pictureURL` | The snapshot — fetch it with [4.11](#411-pictures-event-snapshots-and-face-photos) |
| `totalMatches` / `numOfMatches` | All matching events / how many are in this page |
| `responseStatusStrg` | `MORE` = ask for the next page, `OK` = done |

Paging: ask again with `searchResultPosition` + `numOfMatches` until `responseStatusStrg` is `OK`. A ready loop is in
[recipe 5.1](#51-new-check-ins-every-minute).

### 4.8 Count events

`GET /<terminal>/ISAPI/AccessControl/AcsEventTotalNum?format=json` — no body: all events in the terminal's log.

`POST` the same path with a filter to count only matching events:

```bash
curl -s -X POST "$B/entrance/ISAPI/AccessControl/AcsEventTotalNum?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventTotalNumCond":{"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

```json
{"AcsEventTotalNum": {"totalNum": 84}}
```

### 4.9 Face library capabilities

`GET /<terminal>/ISAPI/Intelligent/FDLib/capabilities?format=json` — no body. Shows face photo limits (size,
format) for this firmware.

### 4.10 List faces

`POST /<terminal>/ISAPI/Intelligent/FDLib/FDSearch?format=json`

Body:

| Field | Required | Meaning |
|---|---|---|
| `searchResultPosition` | yes | Where to start: 0, then 30, 60, … |
| `maxResults` | yes | Page size, e.g. 30 |
| `faceLibType` | yes | `"blackFD"` (the terminal's face library) |
| `FDID` | yes | `"1"` |
| `FPID` | no | Only this person's face (their `employeeNo`) |

```bash
curl -s -X POST "$B/entrance/ISAPI/Intelligent/FDLib/FDSearch?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"searchResultPosition":0,"maxResults":30,"faceLibType":"blackFD","FDID":"1"}'
```

```json
{"responseStatusStrg": "MORE", "numOfMatches": 30, "totalMatches": 150,
 "MatchList": [
   {"FPID": "25", "faceURL": "http://192.168.1.50/LOCALS/pic/enrlFace/0/0000000025.jpg@WEB000000000045"}
 ]}
```

`FPID` = the person's `employeeNo`. Fetch the photo with [4.11](#411-pictures-event-snapshots-and-face-photos).

### 4.11 Pictures (event snapshots and face photos)

`GET /<terminal>/LOCALS/pic/…` — no body. Answer: the JPEG image.

Events give `pictureURL` and faces give `faceURL`. Both point into the site's own network
(`http://192.168.1.50/…`), which you can't reach. **Remove `http://<ip>` and ask the gateway for the rest:**

```
pictureURL:   http://192.168.1.50/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123
ask for:      $B/entrance/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123
```

```bash
curl -s "$B/entrance/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123" \
  -H "Authorization: Bearer $T" -o snapshot.jpeg
```

```python
import re
path = re.sub(r"^https?://[^/]+", "", event["pictureURL"])          # keep only /LOCALS/pic/...
jpeg = requests.get(f"{B}/entrance{path}", headers=H).content
```

Only `GET`, only `/LOCALS/pic/….jpg`/`.jpeg` paths, no query string. Read-only logins may use it. Each picture counts
as one request in the rate limit.

### 4.12 Add a person ✏️

`POST /<terminal>/ISAPI/AccessControl/UserInfo/Record?format=json`

Body: exactly `{"UserInfo": {...}}` with only these fields:

| Field | Required | Allowed values |
|---|---|---|
| `employeeNo` | **yes** | 1–32 letters, digits, `_` or `-`. The person's ID — choose it, keep it the same on every terminal. |
| `name` | no | Text, up to 64 characters |
| `userType` | no | `"normal"` |
| `gender` | no | `"male"`, `"female"`, `"unknown"` |
| `Valid` | no | `{"enable": true, "beginTime": "2026-01-01T00:00:00", "endTime": "2037-12-31T23:59:59"}` — when the person may enter. Optional `"timeType": "local"` or `"UTC"`; times may end with `+05:00`. |
| `doorRight` | no | `"1"` |
| `RightPlan` | no | `[{"doorNo": 1, "planTemplateNo": "1"}]` (= door 1, any time) |

```bash
curl -s -X POST "$B/entrance/ISAPI/AccessControl/UserInfo/Record?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Ali Valiyev","userType":"normal","gender":"male",
       "Valid":{"enable":true,"beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"},
       "doorRight":"1","RightPlan":[{"doorNo":1,"planTemplateNo":"1"}]}}'
```

```json
{"statusCode": 1, "statusString": "OK", "subStatusCode": "ok"}
```

The person can't get in by face until you also [add their face](#414-add-a-face-photo-). Any other field (a PIN
`password`, `localUIRight`, other doors, …) is refused with `403` and the reason.

### 4.13 Change or disable a person ✏️

`PUT /<terminal>/ISAPI/AccessControl/UserInfo/Modify?format=json`

Same body and fields as [4.12](#412-add-a-person-). `employeeNo` says who; send only what changes.

**Change a name:**

```bash
curl -s -X PUT "$B/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Ali Valiyev Jr"}}'
```

**Disable (someone who left).** There's no hard delete: the person stays on the terminal, can't get in, and their
history stays.

```bash
curl -s -X PUT "$B/entrance/ISAPI/AccessControl/UserInfo/Modify?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","Valid":{"enable":false,
       "beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"}}}'
```

**Enable again:** the same with `"enable": true`.

### 4.14 Add a face photo ✏️

`POST /<terminal>/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json` — `multipart/form-data` with exactly two parts:

| Part | Content |
|---|---|
| `FaceDataRecord` (text field) | `{"faceLibType": "blackFD", "FDID": "1", "FPID": "<employeeNo>"}` |
| one file (any field name) | the photo, **JPEG** (`image/jpeg`) |

```bash
curl -s -X POST "$B/entrance/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json" \
  -H "Authorization: Bearer $T" \
  -F 'FaceDataRecord={"faceLibType":"blackFD","FDID":"1","FPID":"25"};type=application/json' \
  -F 'img=@ali.jpg;type=image/jpeg'
```

```python
import json
r = requests.post(f"{B}/entrance/ISAPI/Intelligent/FDLib/FaceDataRecord", params={"format": "json"}, headers=H,
                  files={"FaceDataRecord": (None, json.dumps({"faceLibType": "blackFD", "FDID": "1", "FPID": "25"}),
                                            "application/json"),
                         "img": ("ali.jpg", open("ali.jpg", "rb"), "image/jpeg")})
```

- Add the person ([4.12](#412-add-a-person-)) first; `FPID` is their `employeeNo`.
- Photo: one face, from the front, good light, plain background; small JPEG (under 200 KB is safest — see
  [4.9](#49-face-library-capabilities)).
- A face can be **added, not replaced**. To change someone's face, ask your administrator.
- `faceURL` (making the terminal download a photo from a link) is not accepted.

### 4.15 What is never allowed

For every login, the gateway refuses with `403` — nothing reaches the terminal:

- opening or locking doors, remote control;
- device settings: network, time, accounts, HTTP/event hosts, any configuration;
- reboot, factory reset, firmware upgrade;
- deleting persons or faces (use [disable](#413-change-or-disable-a-person-) instead), replacing a face;
- giving a person admin rights, a PIN, another user type or other doors;
- any path, method or query string not listed in [section 4](#4-all-requests).

---

## 5. Recipes

### 5.1 New check-ins every minute

Events stay in the terminal's log, so poll: every minute ask for the last few minutes, page through, and skip events
you already have (by `serialNo`).

```python
import time, requests
from datetime import datetime, timedelta, timezone

B = "https://terminal.example.com"
LOGIN, PASSWORD = "<LOGIN>", "<PASSWORD>"
TZ = timezone(timedelta(hours=5))
TERMINALS = ["entrance", "exit"]
session = requests.Session()
seen = {t: set() for t in TERMINALS}          # in real code: store in your database

def login():
    r = session.post(f"{B}/token", json={"login": LOGIN, "password": PASSWORD})
    r.raise_for_status()
    session.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

def call(method, path, **kw):
    r = session.request(method, B + path, **kw)
    if r.status_code == 401:                     # token expired: log in again, repeat once
        login()
        r = session.request(method, B + path, **kw)
    return r

def events(terminal, start, end):
    pos = 0
    while True:
        r = call("POST", f"/{terminal}/ISAPI/AccessControl/AcsEvent", params={"format": "json"}, json={
            "AcsEventCond": {"searchID": "poll", "searchResultPosition": pos, "maxResults": 30, "major": 5,
                             "minor": 75, "startTime": start.isoformat(timespec="seconds"),
                             "endTime": end.isoformat(timespec="seconds")}})
        if r.status_code != 200:
            print(terminal, r.status_code, r.text[:200])     # 504 = site offline; try again next minute
            return
        page = r.json()["AcsEvent"]
        yield from page.get("InfoList", [])
        pos += page.get("numOfMatches", 0)
        if page.get("responseStatusStrg") != "MORE" or not page.get("numOfMatches"):
            return

login()
while True:
    now = datetime.now(TZ).replace(microsecond=0)
    for t in TERMINALS:
        for e in events(t, now - timedelta(minutes=10), now):   # overlap: nothing is missed
            if e["serialNo"] in seen[t]:
                continue
            seen[t].add(e["serialNo"])
            print(t, e["time"], e.get("employeeNoString"), e.get("name"))   # save it
    time.sleep(60)
```

If the site was offline for a while, nothing is lost: ask for the missed time window once it's back.

### 5.2 A day's attendance

Read the day's events from **entrance** and **exit** (as in 5.1, with `startTime` 00:00 and `endTime` 23:59). For
each `employeeNoString`: the first entrance event = arrival, the last exit event = leaving.

### 5.3 A new employee

On **each** terminal (entrance and exit):

1. [Add the person](#412-add-a-person-) with an `employeeNo` you choose (the same on both terminals).
2. [Add their face](#414-add-a-face-photo-) with `FPID` = that `employeeNo`.
3. Check: [list persons](#45-list-persons) with `EmployeeNoList` shows `numOfFace: 1`.

### 5.4 Someone who left

[Disable them](#413-change-or-disable-a-person-) on **each** terminal. Their history stays.

### 5.5 Download all faces

```python
import re, time
pos = 0
while True:
    r = call("POST", "/entrance/ISAPI/Intelligent/FDLib/FDSearch", params={"format": "json"},
             json={"searchResultPosition": pos, "maxResults": 30, "faceLibType": "blackFD", "FDID": "1"}).json()
    for m in r.get("MatchList", []):
        path = re.sub(r"^https?://[^/]+", "", m["faceURL"])
        open(f"{m['FPID']}.jpg", "wb").write(call("GET", f"/entrance{path}").content)
        time.sleep(0.6)                           # stay under the rate limit
    pos += r.get("numOfMatches", 0)
    if r.get("responseStatusStrg") != "MORE" or not r.get("numOfMatches"):
        break
```

---

## 6. Errors and limits

**Gateway errors** are JSON: `{"detail": "<what went wrong>"}`.

| Code | Meaning | What to do |
|---|---|---|
| `400` | The body could not be read (broken multipart), or the path is malformed | Fix the request |
| `401` | No token, wrong token, or it expired | Log in again ([section 3](#3-log-in-get-a-token)) |
| `403` | Not on the allowed list, a body field not allowed (`detail` says which), or your login is read-only | Check [section 4](#4-all-requests) |
| `404` | No such terminal, or it isn't assigned to you | Check the terminal name; ask your administrator |
| `409` | The device behind the tunnel isn't the expected terminal — nothing was sent | Tell your administrator |
| `429` | Too many requests, or too many failed logins | Wait (see limits below) |
| `502` / `503` | The terminal rejected the gateway's own login, or its answer was too large | Tell your administrator |
| `504` | The terminal can't be reached (site computer or internet down) | Try again later; nothing is lost |

**Terminal errors** come back unchanged, with the terminal's status code, e.g.:

```json
{"statusCode": 4, "statusString": "Invalid Operation", "subStatusCode": "employeeNoAlreadyExist"}
```

`subStatusCode` tells you why (here: that `employeeNo` already exists — use [Modify](#413-change-or-disable-a-person-)).

**Limits** (defaults; your administrator may change them):

| What | Limit |
|---|---|
| Log in (`/token`) | 10 a minute per IP |
| Wrong passwords | 10 → that login is locked for 15 minutes (30 from one IP → that IP) |
| Terminal requests (incl. pictures) | 120 a minute per login; 5 a second per IP (short bursts of 20 are fine); 10 at once per IP |
| Writes (✏️) | 30 a minute and 500 a day per login |
| Answer size | 20 MB |
| Token | 1 hour |

---

## 7. Good to know

- **Nothing is lost while the site is offline.** The terminal keeps its log; read the missed window when it's back
  (`504` until then).
- **Two terminals, two lists.** Persons and faces added to `entrance` are not on `exit` — add them to both.
- **Same `employeeNo` everywhere.** It links persons, faces and events, and the entrance and exit terminals.
- **Times are the terminal's clock** ([4.2](#42-terminal-clock)), with the time zone in every value.
- **Every request is logged** by the gateway (who, which terminal, which path, result — not the bodies).
- **Firmware differences:** if a field doesn't work, the `capabilities` requests (4.3, 4.6, 4.9) show what this
  terminal supports.
