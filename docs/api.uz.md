# terminal-gateway — dasturchilar uchun (API, o‘zbekcha)

Ustaxonadagi Hikvision yuz terminallariga (masalan DS-K1T343MFWX) **ISAPI** so'rovlarini internet orqali
yuborish. Siz oddiy HTTPS so'rov yuborasiz; shlyuz uni himoyalangan tunnel orqali terminalga yetkazadi va
terminal javobini o'zgartirmasdan qaytaradi.

Asosiy manzil: `https://terminal.example.com`

## 1. Token olish

```http
POST /token
Content-Type: application/json

{"login": "<login>", "password": "<parol>"}
```

Javob:

```json
{"access_token": "q3Y…", "token_type": "Bearer", "expires_in": 3600}
```

Token **1 soat** amal qiladi. Keyingi barcha so'rovlarda:

```
Authorization: Bearer <access_token>
```

Login va parolni administrator beradi. Parol faqat bir marta ko'rsatiladi; yo'qolsa administrator yangisini
yaratadi (eski parol va tokenlar shu zahoti ishlamay qoladi).

## 2. ISAPI so'rovlari

Manzil: `https://terminal.example.com/<terminal>/ISAPI/...` — `<terminal>` administrator bergan nom,
masalan `kirish` yoki `chiqish`. Tana va `?format=json` Hikvision ISAPI hujjatidagidek yuboriladi.
Terminal logini/parolini **siz yubormaysiz** — shlyuz o'zi qo'shadi.

### Ruxsat etilgan so'rovlar

| Usul | Yo'l | Nima uchun |
|---|---|---|
| GET | `/ISAPI/System/deviceInfo` | Qurilma: model, seriya, proshivka |
| GET | `/ISAPI/System/time` | Terminal vaqti |
| GET | `/ISAPI/AccessControl/UserInfo/capabilities` | Imkoniyatlar |
| GET | `/ISAPI/AccessControl/UserInfo/Count` | Hodimlar soni |
| POST | `/ISAPI/AccessControl/UserInfo/Search` | Hodimlar ro'yxati |
| GET | `/ISAPI/AccessControl/AcsEvent/capabilities` | Hodisalar imkoniyatlari |
| POST | `/ISAPI/AccessControl/AcsEvent` | **Kelish-ketish hodisalari** (terminal xotirasidan) |
| GET/POST | `/ISAPI/AccessControl/AcsEventTotalNum` | Hodisalar soni |
| GET | `/ISAPI/Intelligent/FDLib/capabilities` | Yuz bazasi imkoniyatlari |
| POST | `/ISAPI/Intelligent/FDLib/FDSearch` | Yuz yozuvlarini qidirish |
| GET | `/LOCALS/pic/...` — hodisaning `pictureURL` yoki yuzning `faceURL` yo'li (`http://<ip>` qismisiz) | **Hodisa surati / yuz surati** (JPEG) |
| POST | `/ISAPI/AccessControl/UserInfo/Record` | **Hodim qo'shish** ✏️ |
| PUT | `/ISAPI/AccessControl/UserInfo/Modify` | **O'zgartirish / o'chirish (soft)** ✏️ |
| POST | `/ISAPI/Intelligent/FDLib/FaceDataRecord` | **Yuz rasmi qo'shish** ✏️ |

✏️ — yozish. «Faqat o'qish» huquqli loginlar uchun yopiq.

Ro'yxatda yo'q har qanday so'rov (eshik ochish, sozlamalar, qayta yuklash, hodimni butunlay o'chirish, yuz rasmini
almashtirish va h.k.) **403** bilan rad etiladi va terminalga yetib bormaydi.

### Shlyuz nimani tekshiradi

- **Query:** faqat `?format=json` (yoki hech narsa).
- **Tanasiz so'rovlar** (GET) tana yubormasligi kerak.
- **Qidiruvlar** (`UserInfo/Search`, `AcsEvent`, `AcsEventTotalNum`, `FDSearch`): JSON obyekt,
  `Content-Type: application/json`.
- **Hodim qo'shish / o'zgartirish:** aynan `{"UserInfo": {...}}`, faqat shu maydonlar bilan:

  | Maydon | Ruxsat |
  |---|---|
  | `employeeNo` | majburiy; 1–32 ta harf, raqam, `_` yoki `-` |
  | `name` | matn, 64 belgigacha |
  | `userType` | `"normal"` |
  | `gender` | `"male"`, `"female"`, `"unknown"` |
  | `doorRight` | `"1"` |
  | `RightPlan` | `[{"doorNo": 1, "planTemplateNo": "1"}]` |
  | `Valid` | `enable` (true/false), `beginTime`, `endTime` (`2026-01-01T00:00:00`, ixtiyoriy `+05:00`), `timeType` (`"local"`/`"UTC"`) |

  Boshqa maydonlar (PIN `password`, `localUIRight`, boshqa eshiklar, ...) rad etiladi.
- **Yuz rasmi:** `multipart/form-data`, aynan bitta `FaceDataRecord` maydoni =
  `{"faceLibType": "blackFD", "FDID": "1", "FPID": "<employeeNo>"}` va aynan bitta **JPEG** fayl. `faceURL` qabul
  qilinmaydi. Yuz faqat qo'shiladi, almashtirilmaydi — buning uchun administratorga murojaat qiling.
- **Har bir so'rovdan oldin** shlyuz tunnel ortidagi qurilmaning seriya raqamini tekshiradi (bir necha daqiqa
  eslab qoladi).
- Javob terminalning kodi va tanasi bilan qaytadi; turi `application/json`, `application/xml`, `image/jpeg` yoki
  `application/octet-stream`. 20 MB dan katta javoblar rad etiladi.

### Hodimni o'chirish = faolsizlantirish

To'liq o'chirish yopiq. Hodim terminalda qoladi, lekin kira olmaydi; tarix saqlanadi:

```http
PUT /kirish/ISAPI/AccessControl/UserInfo/Modify?format=json
Authorization: Bearer <token>
Content-Type: application/json

{"UserInfo": {"employeeNo": "25", "Valid": {"enable": false,
  "beginTime": "2026-01-01T00:00:00", "endTime": "2037-12-31T23:59:59"}}}
```

Qaytarish — xuddi shu so'rov `"enable": true` bilan. Ikkala terminal (kirish va chiqish) uchun alohida yuboring.

### Misollar

**Bugungi kelish-ketishlar (sahifalab):**

```bash
B=https://terminal.example.com
T=$(curl -s -X POST $B/token -H "Content-Type: application/json" \
     -d '{"login":"<LOGIN>","password":"<PAROL>"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s -X POST "$B/kirish/ISAPI/AccessControl/AcsEvent?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"AcsEventCond":{"searchID":"1","searchResultPosition":0,"maxResults":30,"major":5,"minor":75,
       "startTime":"2026-01-15T00:00:00+05:00","endTime":"2026-01-15T23:59:59+05:00"}}'
```

Javobda `responseStatusStrg` = `"MORE"` bo'lsa — `searchResultPosition`ni oshirib qayta so'rang.

**Hodim qo'shish:**

```bash
curl -s -X POST "$B/kirish/ISAPI/AccessControl/UserInfo/Record?format=json" \
  -H "Authorization: Bearer $T" -H "Content-Type: application/json" \
  -d '{"UserInfo":{"employeeNo":"25","name":"Vali","userType":"normal",
       "Valid":{"enable":true,"beginTime":"2026-01-01T00:00:00","endTime":"2037-12-31T23:59:59"},
       "doorRight":"1","RightPlan":[{"doorNo":1,"planTemplateNo":"1"}]}}'
```

**Yuz rasmi (multipart):**

```bash
curl -s -X POST "$B/kirish/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json" \
  -H "Authorization: Bearer $T" \
  -F 'FaceDataRecord={"faceLibType":"blackFD","FDID":"1","FPID":"25"};type=application/json' \
  -F 'img=@vali.jpg;type=image/jpeg'
```

Aniq maydonlar terminal proshivkasiga bog'liq — `capabilities` so'rovlari ko'rsatadi.

### Suratlar

Hodisalar va yuz yozuvlari terminalning o'z tarmog'idagi surat manzilini beradi, masalan
`"pictureURL": "http://192.168.1.50/LOCALS/pic/acsLinkCap/202612_00/08_011749_30075_0.jpeg@WEB000000000011"`.
`http://<ip>` qismini olib tashlang va qolganini gateway'dan so'rang — faqat GET, faqat o'qish loginlari ham mumkin:

```bash
curl -s "$B/entrance/LOCALS/pic/acsLinkCap/202612_00/08_011749_30075_0.jpeg@WEB000000000011" \
  -H "Authorization: Bearer $T" -o snapshot.jpeg
```

## 3. Xatolar

Shlyuz xatolari: `{"detail": "<izoh, ingliz tilida>"}`. Terminalning o'z javoblari (ISAPI `statusCode`,
`subStatusCode`) o'zgartirilmasdan qaytadi.

| Kod | Ma'nosi |
|---|---|
| 401 | Token yo'q, noto'g'ri yoki muddati o'tgan — yangi token oling |
| 400 | Tanani o'qib bo'lmadi (buzilgan multipart) |
| 403 | So'rov ro'yxatda yo'q, tanada ruxsat etilmagan maydon bor (sababi `detail`da), yoki sizda faqat o'qish huquqi |
| 404 | Bunday terminal yo'q yoki sizga ruxsat berilmagan |
| 409 | Tunnel ortidagi qurilma kutilgan terminal emas — hech narsa yozilmadi |
| 429 | Juda ko'p so'rov (token: 10/daqiqa, ISAPI: 120/daqiqa, yozish: 30/daqiqa va 500/kun) yoki ko'p noto'g'ri login (15 daqiqaga bloklanadi) — kuting |
| 502 / 503 | Terminal shlyuz loginini qabul qilmadi yoki javobi juda katta — administratorga xabar bering |
| 504 | Terminal bilan aloqa yo'q (tunnel yoki ustaxonadagi noutbuk o'chiq) — keyinroq qayta urinib ko'ring |

Terminal hodisalarni o'z xotirasida saqlaydi, shuning uchun aloqa uzilganda ham hech narsa yo'qolmaydi —
aloqa tiklangach `AcsEvent` bilan o'qing.

## 4. Xavfsizlik

- Login, parol va tokenni kodga yozmang — maxfiy sozlamalarda saqlang.
- Shlyuzda parol va tokenlar faqat bir tomonlama hash ko'rinishida saqlanadi: hech kim ularni o'qiy olmaydi.
- Har bir so'rov jurnalga yoziladi (kim, qaysi terminal, qaysi yo'l, natija — tana emas).
