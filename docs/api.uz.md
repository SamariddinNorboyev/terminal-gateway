# Terminal gateway — dasturchilar uchun API

English: [api.md](api.md)

Gateway yordamida ustaxonadagi Hikvision yuz terminallari bilan istalgan joydan, oddiy HTTPS orqali ishlaysiz.
Tizimga kirasiz, token olasiz va gateway'ga **Hikvision'ning o'z ISAPI so'rovlarini** yuborasiz. Gateway har bir
so'rovni tekshiradi, shifrlangan tunnel orqali terminalga yetkazadi va terminal javobini o'zgartirmasdan qaytaradi.

Sizga terminal paroli, VPN yoki ustaxona tarmog'ida bo'lish **kerak emas**.

---

## Mundarija

1. [Tez boshlash (3 ta buyruq)](#1-tez-boshlash)
2. [Asosiy qoidalar](#2-asosiy-qoidalar) — manzil, terminal nomlari, sarlavhalar, JSON, vaqt, sahifalash
3. [Tizimga kirish: token olish](#3-tizimga-kirish-token-olish)
4. [Barcha so'rovlar](#4-barcha-sorovlar) — har bir ruxsat etilgan so'rov: tanasi, javobi, misoli
   - O'qish: [qurilma haqida](#41-qurilma-haqida) · [soat](#42-terminal-soati) · [shaxs imkoniyatlari](#43-shaxs-imkoniyatlari) · [shaxslar soni](#44-shaxslar-soni) · [shaxslar ro'yxati](#45-shaxslar-royxati) · [hodisa imkoniyatlari](#46-hodisa-imkoniyatlari) · [**hodisalar**](#47-hodisalar-kelib-ketishlar) · [hodisalar soni](#48-hodisalar-soni) · [yuz bazasi imkoniyatlari](#49-yuz-bazasi-imkoniyatlari) · [yuzlar ro'yxati](#410-yuzlar-royxati) · [**suratlar**](#411-suratlar-hodisa-surati-va-yuz-surati)
   - Yozish ✏️: [shaxs qo'shish](#412-shaxs-qoshish-) · [shaxsni o'zgartirish / o'chirib qo'yish](#413-shaxsni-ozgartirish-yoki-ochirib-qoyish-) · [yuz surati qo'shish](#414-yuz-surati-qoshish-)
   - [Hech qachon ruxsat etilmaydi](#415-hech-qachon-ruxsat-etilmaydi)
5. [Tayyor yechimlar](#5-tayyor-yechimlar) — har daqiqada yangi kelishlar, kunlik davomat, yangi xodim, ketgan xodim, barcha yuzlar
6. [Xatolar va cheklovlar](#6-xatolar-va-cheklovlar)
7. [Bilib qo'ying](#7-bilib-qoying)

---

## 1. Tez boshlash

```bash
B=https://terminal.example.com          # administrator bergan gateway manzili

# 1. tizimga kirish (token 1 soat amal qiladi)
T=$(curl -s -X POST $B/token -H "Content-Type: application/json" \
     -d '{"login":"<LOGIN>","password":"<PAROL>"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. terminal javob beryaptimi?
curl -s $B/kirish/ISAPI/System/deviceInfo -H "Authorization: Bearer $T"

# 3. bugungi yuz orqali kelishlar
curl -s -X POST "$B/kirish/ISAPI/AccessControl/AcsEvent?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

---

## 2. Asosiy qoidalar

| | |
|---|---|
| **Manzil** | `https://<gateway>/<terminal>/<terminal yo'li>` — masalan `https://terminal.example.com/kirish/ISAPI/System/deviceInfo` |
| **`<terminal>`** | Terminalning gateway'dagi nomi, uni administrator beradi (masalan `kirish`, `chiqish`). Faqat loginingizga biriktirilgan terminallardan foydalana olasiz. |
| **Token** | Har bir so'rovda `Authorization: Bearer <token>` bo'lishi shart ([3-bo'lim](#3-tizimga-kirish-token-olish)). |
| **Terminal logini** | Hech qachon yubormang. Gateway terminalga o'zi kiradi. |
| **JSON yoki XML** | JSON olish va yuborish uchun `?format=json` qo'shing. Busiz terminal javoblarining ko'pi XML bo'ladi. `?format=json` — qabul qilinadigan **yagona** so'rov parametri. |
| **Tana (body)** | Tanali so'rovlar `Content-Type: application/json` yuboradi (yuz surati: `multipart/form-data`). GET so'rovlar tana yubormaydi. |
| **Vaqt** | `YYYY-MM-DDThh:mm:ss+05:00` — vaqt zonasini doim qo'shing. |
| **Sahifalash** | Ro'yxatlar sahifalab keladi. `searchResultPosition` (0, 30, 60, …) va `maxResults` (30) bering. Yana ma'lumot qolgan bo'lsa javobda `"responseStatusStrg": "MORE"`, oxirgi sahifada `"OK"`. Bitta qidiruvni sahifalaganda `searchID` bir xil qolsin. |
| **Har bir terminal alohida** | Kirish va chiqish terminallarining shaxslari, yuzlari va hodisalari alohida. Ikkalasidan o'qing, ikkalasiga yozing. |
| **Faqat o'qish loginlari** | Barcha o'qish so'rovlari (4.1–4.11) ishlaydi. Yozish so'rovlari (✏️) 403 bilan rad etiladi. |

Quyidagi misollarda `kirish` ishlatilgan; o'zingizning terminal nomlaringizni qo'ying. Javoblar qisqartirilgan
misol — aniq maydonlar terminal proshivkasiga bog'liq.

---

## 3. Tizimga kirish: token olish

```http
POST /token
Content-Type: application/json

{"login": "<login>", "password": "<parol>"}
```

Javob `200`:

```json
{"access_token": "q3Y…", "token_type": "Bearer", "expires_in": 3600}
```

- Token **1 soat** amal qiladi (`expires_in` soniya). Keyin qaytadan kiring. Yaxshi dastur `401` olganda qaytadan
  kiradi va so'rovni bir marta takrorlaydi.
- Login yoki parol noto'g'ri: `401`. 10 marta noto'g'ri paroldan keyin login 15 daqiqaga bloklanadi (to'g'ri parol
  bilan ham) — [6-bo'lim](#6-xatolar-va-cheklovlar).
- Login va parolni administrator yaratadi. Parol unga faqat bir marta ko'rsatiladi; yo'qolsa yangisini yaratadi,
  shunda eski parol va barcha tokenlar shu zahoti ishlamay qoladi.

Python:

```python
import requests

B = "https://terminal.example.com"
token = requests.post(f"{B}/token", json={"login": "<LOGIN>", "password": "<PAROL>"}).json()["access_token"]
H = {"Authorization": f"Bearer {token}"}
```

---

## 4. Barcha so'rovlar

| # | Metod | Yo'l (`/<terminal>` dan keyin) | Nima uchun | Turi |
|---|---|---|---|---|
| 4.1 | GET | `/ISAPI/System/deviceInfo` | Model, seriya raqami, proshivka | o'qish |
| 4.2 | GET | `/ISAPI/System/time` | Terminal soati va vaqt zonasi | o'qish |
| 4.3 | GET | `/ISAPI/AccessControl/UserInfo/capabilities` | Bu proshivka qaysi shaxs maydonlarini qo'llaydi | o'qish |
| 4.4 | GET | `/ISAPI/AccessControl/UserInfo/Count` | Nechta shaxs bor | o'qish |
| 4.5 | POST | `/ISAPI/AccessControl/UserInfo/Search` | Shaxslar ro'yxati | o'qish |
| 4.6 | GET | `/ISAPI/AccessControl/AcsEvent/capabilities` | Bu proshivka qaysi hodisa filtrlarini qo'llaydi | o'qish |
| 4.7 | POST | `/ISAPI/AccessControl/AcsEvent` | **Hodisalar: kim, qachon keldi** | o'qish |
| 4.8 | GET / POST | `/ISAPI/AccessControl/AcsEventTotalNum` | Nechta hodisa bor | o'qish |
| 4.9 | GET | `/ISAPI/Intelligent/FDLib/capabilities` | Yuz bazasi imkoniyatlari | o'qish |
| 4.10 | POST | `/ISAPI/Intelligent/FDLib/FDSearch` | Yuzlar ro'yxati (surat yo'llari bilan) | o'qish |
| 4.11 | GET | `/LOCALS/pic/…` | **Hodisa surati yoki yuz surati (JPEG)** | o'qish |
| 4.12 | POST | `/ISAPI/AccessControl/UserInfo/Record` | Shaxs qo'shish | ✏️ yozish |
| 4.13 | PUT | `/ISAPI/AccessControl/UserInfo/Modify` | Shaxsni o'zgartirish yoki o'chirib qo'yish | ✏️ yozish |
| 4.14 | POST | `/ISAPI/Intelligent/FDLib/FaceDataRecord` | Yuz surati qo'shish | ✏️ yozish |

Boshqa har qanday so'rov `403` bilan rad etiladi va terminalga yetib bormaydi.

### 4.1 Qurilma haqida

`GET /<terminal>/ISAPI/System/deviceInfo` — tanasiz. Javob XML.

```bash
curl -s $B/kirish/ISAPI/System/deviceInfo -H "Authorization: Bearer $T"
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

"Ping" sifatida ishlating: javob kelsa, terminal ulangan.

### 4.2 Terminal soati

`GET /<terminal>/ISAPI/System/time` — tanasiz. Javob XML.

```bash
curl -s $B/kirish/ISAPI/System/time -H "Authorization: Bearer $T"
```

```xml
<Time>
  <timeMode>NTP</timeMode>
  <localTime>2026-01-15T08:00:00+05:00</localTime>
  <timeZone>CST-5:00:00</timeZone>
</Time>
```

Hodisa vaqtlari shu soatdan olinadi. Soat noto'g'ri bo'lsa administratorga ayting — gateway uni o'zgartira olmaydi.

### 4.3 Shaxs imkoniyatlari

`GET /<terminal>/ISAPI/AccessControl/UserInfo/capabilities?format=json` — tanasiz.

Bu proshivka qaysi shaxs maydonlari va cheklovlarini qo'llashini ko'rsatadi (masalan `name` eng ko'pi necha belgi,
nechta shaxs sig'adi). Ishni boshlaganda bir marta o'qib chiqing.

### 4.4 Shaxslar soni

`GET /<terminal>/ISAPI/AccessControl/UserInfo/Count?format=json` — tanasiz.

```bash
curl -s "$B/kirish/ISAPI/AccessControl/UserInfo/Count?format=json" -H "Authorization: Bearer $T"
```

```json
{"UserInfoCount": {"userNumber": 152, "bindFaceUserNumber": 150}}
```

`userNumber` = shaxslar soni, `bindFaceUserNumber` = yuzi bor shaxslar soni.

### 4.5 Shaxslar ro'yxati

`POST /<terminal>/ISAPI/AccessControl/UserInfo/Search?format=json`

Tana:

| Maydon | Majburiy | Ma'nosi |
|---|---|---|
| `UserInfoSearchCond.searchID` | ha | Istalgan matn, masalan `"1"`. Sahifalaganda o'zgartirmang. |
| `UserInfoSearchCond.searchResultPosition` | ha | Qayerdan boshlash: 0, keyin 30, 60, … |
| `UserInfoSearchCond.maxResults` | ha | Sahifa hajmi, masalan 30 (terminal kamroq qaytarishi mumkin) |
| `UserInfoSearchCond.EmployeeNoList` | yo'q | Faqat shu shaxslar: `[{"employeeNo": "25"}]` |

```bash
curl -s -X POST "$B/kirish/ISAPI/AccessControl/UserInfo/Search?format=json" \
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

`employeeNo` — shaxsning terminaldagi ID raqami. Xuddi shu qiymat hodisalarda (`employeeNoString`) va yuzlarda
(`FPID`) chiqadi. `Valid.enable: false` — shaxs o'chirib qo'yilgan (kira olmaydi).

### 4.6 Hodisa imkoniyatlari

`GET /<terminal>/ISAPI/AccessControl/AcsEvent/capabilities?format=json` — tanasiz.

Bu proshivkada [4.7](#47-hodisalar-kelib-ketishlar) qaysi filtrlarni qabul qilishini (masalan `employeeNoString`,
`timeReverseOrder`, `beginSerialNo`) va eng katta sahifa hajmini ko'rsatadi.

### 4.7 Hodisalar (kelib-ketishlar)

`POST /<terminal>/ISAPI/AccessControl/AcsEvent?format=json`

Terminal o'z hodisalar jurnalini saqlaydi. Bu so'rov o'shani o'qiydi: kim tanildi, qachon va qanday surat olindi.

Tana:

| Maydon | Majburiy | Ma'nosi |
|---|---|---|
| `AcsEventCond.searchID` | ha | Istalgan matn, masalan `"1"`. Sahifalaganda o'zgartirmang. |
| `AcsEventCond.searchResultPosition` | ha | Qayerdan boshlash: 0, keyin 30, 60, … |
| `AcsEventCond.maxResults` | ha | Sahifa hajmi, masalan 30 (terminal kamroq qaytarishi mumkin) |
| `AcsEventCond.major` | ha | Hodisa guruhi. `5` = kirish hodisalari. |
| `AcsEventCond.minor` | ha | Hodisa turi. `75` = **yuz tanildi, kirishga ruxsat berildi**. `76` = yuz tanilmadi. |
| `AcsEventCond.startTime` / `endTime` | yo'q | Vaqt oralig'i, masalan `2026-01-15T00:00:00+05:00` |
| `AcsEventCond.employeeNoString` | yo'q | Faqat shu shaxsning hodisalari ([4.6](#46-hodisa-imkoniyatlari) ko'rsatsa) |
| `AcsEventCond.timeReverseOrder` | yo'q | `true` = eng yangisi birinchi ([4.6](#46-hodisa-imkoniyatlari) ko'rsatsa) |

```bash
curl -s -X POST "$B/kirish/ISAPI/AccessControl/AcsEvent?format=json" \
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

| Javob maydoni | Ma'nosi |
|---|---|
| `time` | Qachon bo'lgan (terminal soati bo'yicha) |
| `employeeNoString`, `name` | Kim |
| `serialNo` | Hodisaning terminal jurnalidagi raqami — oldin olganlaringizni tashlab ketish uchun |
| `pictureURL` | Olingan surat — [4.11](#411-suratlar-hodisa-surati-va-yuz-surati) orqali yuklab oling |
| `totalMatches` / `numOfMatches` | Mos keladigan barcha hodisalar / shu sahifadagilar soni |
| `responseStatusStrg` | `MORE` = keyingi sahifani so'rang, `OK` = tugadi |

Sahifalash: `responseStatusStrg` `OK` bo'lguncha `searchResultPosition` + `numOfMatches` bilan qayta so'rang. Tayyor
sikl [5.1-yechimda](#51-har-daqiqada-yangi-kelishlar).

### 4.8 Hodisalar soni

`GET /<terminal>/ISAPI/AccessControl/AcsEventTotalNum?format=json` — tanasiz: terminal jurnalidagi barcha hodisalar.

Faqat mos keladiganlarni sanash uchun shu yo'lga filtr bilan `POST` yuboring:

```bash
curl -s -X POST "$B/kirish/ISAPI/AccessControl/AcsEventTotalNum?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventTotalNumCond":{"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

```json
{"AcsEventTotalNum": {"totalNum": 84}}
```

### 4.9 Yuz bazasi imkoniyatlari

`GET /<terminal>/ISAPI/Intelligent/FDLib/capabilities?format=json` — tanasiz. Bu proshivka uchun yuz surati
cheklovlarini (hajm, format) ko'rsatadi.

### 4.10 Yuzlar ro'yxati

`POST /<terminal>/ISAPI/Intelligent/FDLib/FDSearch?format=json`

Tana:

| Maydon | Majburiy | Ma'nosi |
|---|---|---|
| `searchResultPosition` | ha | Qayerdan boshlash: 0, keyin 30, 60, … |
| `maxResults` | ha | Sahifa hajmi, masalan 30 |
| `faceLibType` | ha | `"blackFD"` (terminalning yuz bazasi) |
| `FDID` | ha | `"1"` |
| `FPID` | yo'q | Faqat shu shaxsning yuzi (uning `employeeNo`'si) |

```bash
curl -s -X POST "$B/kirish/ISAPI/Intelligent/FDLib/FDSearch?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"searchResultPosition":0,"maxResults":30,"faceLibType":"blackFD","FDID":"1"}'
```

```json
{"responseStatusStrg": "MORE", "numOfMatches": 30, "totalMatches": 150,
 "MatchList": [
   {"FPID": "25", "faceURL": "http://192.168.1.50/LOCALS/pic/enrlFace/0/0000000025.jpg@WEB000000000045"}
 ]}
```

`FPID` = shaxsning `employeeNo`'si. Suratni [4.11](#411-suratlar-hodisa-surati-va-yuz-surati) orqali yuklab oling.

### 4.11 Suratlar (hodisa surati va yuz surati)

`GET /<terminal>/LOCALS/pic/…` — tanasiz. Javob: JPEG surat.

Hodisalar `pictureURL`, yuzlar `faceURL` beradi. Ikkalasi ham ustaxonaning ichki tarmog'iga ishora qiladi
(`http://192.168.1.50/…`), unga siz ulana olmaysiz. **`http://<ip>` qismini olib tashlang va qolganini gateway'dan
so'rang:**

```
pictureURL:   http://192.168.1.50/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123
so'rang:      $B/kirish/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123
```

```bash
curl -s "$B/kirish/LOCALS/pic/acsLinkCap/202601_00/15_030112_30075_0.jpeg@WEB000000000123" \
  -H "Authorization: Bearer $T" -o surat.jpeg
```

```python
import re
path = re.sub(r"^https?://[^/]+", "", event["pictureURL"])          # faqat /LOCALS/pic/... qoladi
jpeg = requests.get(f"{B}/kirish{path}", headers=H).content
```

Faqat `GET`, faqat `/LOCALS/pic/…` dagi `.jpg`/`.jpeg` fayllar, so'rov parametrisiz. Faqat o'qish loginlari ham
foydalana oladi. Har bir surat cheklovda bitta so'rov hisoblanadi.

### 4.12 Shaxs qo'shish ✏️

`POST /<terminal>/ISAPI/AccessControl/UserInfo/Record?format=json`

Tana: aynan `{"UserInfo": {...}}`, faqat shu maydonlar bilan:

| Maydon | Majburiy | Ruxsat etilgan qiymatlar |
|---|---|---|
| `employeeNo` | **ha** | 1–32 ta harf, raqam, `_` yoki `-`. Shaxsning ID raqami — o'zingiz tanlaysiz, har bir terminalda bir xil bo'lsin. |
| `name` | yo'q | Matn, 64 belgigacha |
| `userType` | yo'q | `"normal"` |
| `gender` | yo'q | `"male"`, `"female"`, `"unknown"` |
| `Valid` | yo'q | `{"enable": true, "beginTime": "2026-01-01T00:00:00", "endTime": "2037-12-31T23:59:59"}` — shaxs qachon kira oladi. Ixtiyoriy `"timeType": "local"` yoki `"UTC"`; vaqt oxirida `+05:00` bo'lishi mumkin. |
| `doorRight` | yo'q | `"1"` |
| `RightPlan` | yo'q | `[{"doorNo": 1, "planTemplateNo": "1"}]` (= 1-eshik, istalgan vaqt) |

```bash
curl -s -X POST "$B/kirish/ISAPI/AccessControl/UserInfo/Record?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Ali Valiyev","userType":"normal","gender":"male",
       "Valid":{"enable":true,"beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"},
       "doorRight":"1","RightPlan":[{"doorNo":1,"planTemplateNo":"1"}]}}'
```

```json
{"statusCode": 1, "statusString": "OK", "subStatusCode": "ok"}
```

Shaxs yuzi bilan kira olishi uchun uning [yuzini ham qo'shing](#414-yuz-surati-qoshish-). Boshqa har qanday maydon
(PIN `password`, `localUIRight`, boshqa eshiklar, …) sababi bilan `403` qaytaradi.

### 4.13 Shaxsni o'zgartirish yoki o'chirib qo'yish ✏️

`PUT /<terminal>/ISAPI/AccessControl/UserInfo/Modify?format=json`

Tana va maydonlar [4.12](#412-shaxs-qoshish-) bilan bir xil. `employeeNo` kimligini bildiradi; faqat o'zgaradigan
maydonlarni yuboring.

**Ismni o'zgartirish:**

```bash
curl -s -X PUT "$B/kirish/ISAPI/AccessControl/UserInfo/Modify?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Ali Valiyev Jr"}}'
```

**O'chirib qo'yish (ishdan ketgan xodim).** To'liq o'chirish yo'q: shaxs terminalda qoladi, lekin kira olmaydi,
tarixi saqlanadi.

```bash
curl -s -X PUT "$B/kirish/ISAPI/AccessControl/UserInfo/Modify?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","Valid":{"enable":false,
       "beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"}}}'
```

**Qayta yoqish:** xuddi shu so'rov, `"enable": true` bilan.

### 4.14 Yuz surati qo'shish ✏️

`POST /<terminal>/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json` — `multipart/form-data`, aynan ikki qism:

| Qism | Ichida |
|---|---|
| `FaceDataRecord` (matn maydoni) | `{"faceLibType": "blackFD", "FDID": "1", "FPID": "<employeeNo>"}` |
| bitta fayl (istalgan nom) | surat, **JPEG** (`image/jpeg`) |

```bash
curl -s -X POST "$B/kirish/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json" \
  -H "Authorization: Bearer $T" \
  -F 'FaceDataRecord={"faceLibType":"blackFD","FDID":"1","FPID":"25"};type=application/json' \
  -F 'img=@ali.jpg;type=image/jpeg'
```

```python
import json
r = requests.post(f"{B}/kirish/ISAPI/Intelligent/FDLib/FaceDataRecord", params={"format": "json"}, headers=H,
                  files={"FaceDataRecord": (None, json.dumps({"faceLibType": "blackFD", "FDID": "1", "FPID": "25"}),
                                            "application/json"),
                         "img": ("ali.jpg", open("ali.jpg", "rb"), "image/jpeg")})
```

- Avval shaxsni qo'shing ([4.12](#412-shaxs-qoshish-)); `FPID` — uning `employeeNo`'si.
- Surat: bitta yuz, to'g'ridan, yaxshi yorug'lik, oddiy fon; kichik JPEG (200 KB dan kami eng xavfsiz —
  [4.9](#49-yuz-bazasi-imkoniyatlari) ga qarang).
- Yuzni **qo'shish mumkin, almashtirish mumkin emas**. Yuzni almashtirish uchun administratorga murojaat qiling.
- `faceURL` (terminal suratni havoladan o'zi yuklab olishi) qabul qilinmaydi.

### 4.15 Hech qachon ruxsat etilmaydi

Har qanday login uchun gateway `403` bilan rad etadi — terminalga hech narsa yetib bormaydi:

- eshiklarni ochish yoki yopish, masofadan boshqarish;
- qurilma sozlamalari: tarmoq, vaqt, akkauntlar, HTTP/hodisa manzillari, har qanday konfiguratsiya;
- qayta yuklash, zavod sozlamalariga qaytarish, proshivkani yangilash;
- shaxs yoki yuzni o'chirish ([o'chirib qo'yish](#413-shaxsni-ozgartirish-yoki-ochirib-qoyish-) ishlating), yuzni almashtirish;
- shaxsga admin huquqi, PIN, boshqa foydalanuvchi turi yoki boshqa eshiklar berish;
- [4-bo'limda](#4-barcha-sorovlar) yo'q har qanday yo'l, metod yoki so'rov parametri.

---

## 5. Tayyor yechimlar

### 5.1 Har daqiqada yangi kelishlar

Hodisalar terminal jurnalida saqlanadi, shuning uchun so'rab turing: har daqiqada oxirgi bir necha daqiqani so'rang,
sahifalab o'qing va oldin olganlaringizni (`serialNo` bo'yicha) tashlab keting.

```python
import time, requests
from datetime import datetime, timedelta, timezone

B = "https://terminal.example.com"
LOGIN, PASSWORD = "<LOGIN>", "<PAROL>"
TZ = timezone(timedelta(hours=5))
TERMINALS = ["kirish", "chiqish"]
session = requests.Session()
seen = {t: set() for t in TERMINALS}          # haqiqiy dasturda: bazangizda saqlang

def login():
    r = session.post(f"{B}/token", json={"login": LOGIN, "password": PASSWORD})
    r.raise_for_status()
    session.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

def call(method, path, **kw):
    r = session.request(method, B + path, **kw)
    if r.status_code == 401:                     # token eskirdi: qayta kirib, bir marta takrorlaymiz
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
            print(terminal, r.status_code, r.text[:200])     # 504 = ustaxona offlayn; keyingi daqiqada qayta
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
        for e in events(t, now - timedelta(minutes=10), now):   # ustma-ust oraliq: hech narsa tushib qolmaydi
            if e["serialNo"] in seen[t]:
                continue
            seen[t].add(e["serialNo"])
            print(t, e["time"], e.get("employeeNoString"), e.get("name"))   # saqlang
    time.sleep(60)
```

Ustaxona bir muddat offlayn bo'lsa ham hech narsa yo'qolmaydi: qayta ulanganda o'tkazib yuborilgan vaqtni so'rang.

### 5.2 Kunlik davomat

Kunning hodisalarini **kirish** va **chiqish** terminallaridan o'qing (5.1 dagidek, `startTime` 00:00 va `endTime`
23:59). Har bir `employeeNoString` uchun: birinchi kirish hodisasi = kelgan vaqti, oxirgi chiqish hodisasi = ketgan
vaqti.

### 5.3 Yangi xodim

**Har bir** terminalda (kirish va chiqish):

1. O'zingiz tanlagan `employeeNo` bilan [shaxs qo'shing](#412-shaxs-qoshish-) (ikkala terminalda bir xil).
2. `FPID` = shu `employeeNo` bilan [yuzini qo'shing](#414-yuz-surati-qoshish-).
3. Tekshiring: `EmployeeNoList` bilan [shaxslar ro'yxati](#45-shaxslar-royxati) `numOfFace: 1` ko'rsatadi.

### 5.4 Ishdan ketgan xodim

Uni **har bir** terminalda [o'chirib qo'ying](#413-shaxsni-ozgartirish-yoki-ochirib-qoyish-). Tarixi saqlanadi.

### 5.5 Barcha yuzlarni yuklab olish

```python
import re, time
pos = 0
while True:
    r = call("POST", "/kirish/ISAPI/Intelligent/FDLib/FDSearch", params={"format": "json"},
             json={"searchResultPosition": pos, "maxResults": 30, "faceLibType": "blackFD", "FDID": "1"}).json()
    for m in r.get("MatchList", []):
        path = re.sub(r"^https?://[^/]+", "", m["faceURL"])
        open(f"{m['FPID']}.jpg", "wb").write(call("GET", f"/kirish{path}").content)
        time.sleep(0.6)                           # cheklovdan oshmaslik uchun
    pos += r.get("numOfMatches", 0)
    if r.get("responseStatusStrg") != "MORE" or not r.get("numOfMatches"):
        break
```

---

## 6. Xatolar va cheklovlar

**Gateway xatolari** JSON ko'rinishida: `{"detail": "<nima xato bo'ldi>"}`.

| Kod | Ma'nosi | Nima qilish kerak |
|---|---|---|
| `400` | Tanani o'qib bo'lmadi (buzilgan multipart) yoki yo'l noto'g'ri | So'rovni tuzating |
| `401` | Token yo'q, noto'g'ri yoki eskirgan | Qayta kiring ([3-bo'lim](#3-tizimga-kirish-token-olish)) |
| `403` | Ruxsat etilganlar ro'yxatida yo'q, tanadagi maydon ruxsat etilmagan (`detail` qaysiligini aytadi) yoki loginingiz faqat o'qish uchun | [4-bo'limni](#4-barcha-sorovlar) tekshiring |
| `404` | Bunday terminal yo'q yoki sizga biriktirilmagan | Terminal nomini tekshiring; administratordan so'rang |
| `409` | Tunnel ortidagi qurilma kutilgan terminal emas — hech narsa yuborilmadi | Administratorga ayting |
| `429` | So'rovlar juda ko'p yoki noto'g'ri kirishlar juda ko'p | Kuting (cheklovlar pastda) |
| `502` / `503` | Terminal gateway'ning o'z loginini rad etdi yoki javobi juda katta | Administratorga ayting |
| `504` | Terminalga ulanib bo'lmadi (ustaxona kompyuteri yoki interneti o'chgan) | Keyinroq urinib ko'ring; hech narsa yo'qolmaydi |

**Terminal xatolari** o'zgarishsiz, terminalning o'z kodi bilan keladi, masalan:

```json
{"statusCode": 4, "statusString": "Invalid Operation", "subStatusCode": "employeeNoAlreadyExist"}
```

`subStatusCode` sababini aytadi (bu yerda: bunday `employeeNo` allaqachon bor —
[Modify](#413-shaxsni-ozgartirish-yoki-ochirib-qoyish-) ishlating).

**Cheklovlar** (standart qiymatlar; administrator o'zgartirishi mumkin):

| Nima | Cheklov |
|---|---|
| Tizimga kirish (`/token`) | bitta IP dan daqiqasiga 10 ta |
| Noto'g'ri parol | 10 ta → shu login 15 daqiqaga bloklanadi (bitta IP dan 30 ta → shu IP) |
| Terminal so'rovlari (suratlar ham) | bitta login uchun daqiqasiga 120 ta; bitta IP dan soniyasiga 5 ta (qisqa 20 talik to'lqin mumkin); bir vaqtda 10 ta |
| Yozish so'rovlari (✏️) | bitta login uchun daqiqasiga 30 ta va kuniga 500 ta |
| Javob hajmi | 20 MB |
| Token | 1 soat |

---

## 7. Bilib qo'ying

- **Ustaxona offlayn bo'lsa ham hech narsa yo'qolmaydi.** Terminal jurnalini saqlaydi; qayta ulanganda o'tkazib
  yuborilgan vaqtni o'qing (unga qadar `504`).
- **Ikki terminal — ikki ro'yxat.** `kirish` ga qo'shilgan shaxs va yuzlar `chiqish` da yo'q — ikkalasiga qo'shing.
- **`employeeNo` hamma joyda bir xil.** U shaxslar, yuzlar va hodisalarni hamda kirish va chiqish terminallarini
  bog'laydi.
- **Vaqt terminal soati bo'yicha** ([4.2](#42-terminal-soati)), har bir qiymatda vaqt zonasi bilan.
- **Har bir so'rov gateway jurnalida yoziladi** (kim, qaysi terminal, qaysi yo'l, natija — tanalarsiz).
- **Proshivka farqlari:** biror maydon ishlamasa, `capabilities` so'rovlari (4.3, 4.6, 4.9) shu terminal nimani
  qo'llashini ko'rsatadi.
