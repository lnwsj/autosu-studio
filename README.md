# AiSub Studio

เว็บสร้างคำบรรยายและปรับมาตรฐานวิดีโอแบบ self-hosted พัฒนาจาก AutoSu Studio
สำหรับ production target `https://aisub.cutdee.com`

สถานะ acceptance ต้องอ่านจากรายงานรอบล่าสุดใต้ `docs/reports/` เท่านั้น การที่ build,
health หรือ API อย่างใดอย่างหนึ่งผ่าน ไม่ถือว่า product ผ่าน

## ความสามารถหลัก

- สมัคร/เข้าสู่ระบบด้วย short-lived access token และ rotated refresh token
- อัปโหลดวิดีโอแบบ owner-scoped chunks สูงสุด 500 MiB
- เลือก subtitle style, language และ Whisper/Pathumma model ก่อนเริ่มงาน
- ติดตามงานด้วย authenticated polling, ดาวน์โหลด input/output แบบไม่เปิดเผย path
- Normalize resolution, fps, aspect, audio loudness และ preview 5 วินาที
- History, cue editor, SRT/VTT export, rerun และ API token
- readiness ตรวจ database, FFmpeg, worker heartbeat และ model gate

ฟีเจอร์ที่ปิดใน production: guest, public gallery, webhook, raw query-token realtime
และ re-burn ที่ยังไม่สามารถรับประกันว่าไม่ทำ ASR ซ้ำ

## โครงสร้าง

```text
app/                 FastAPI, services, worker, media engines
static/              code-native responsive SPA
tests/               unit + API contract integration tests
deploy/nginx/        bootstrap/final vhost สำหรับ aisub.cutdee.com
deploy/systemd/      isolated aisub-studio service
docs/                study, design, API, topology, runbook และ evidence
data/                local runtime data (ไม่ commit)
```

อ่านรายละเอียดที่:

- `docs/PROGRAM_STUDY.md`
- `ARCHITECTURE.md`
- `docs/API.md`
- `docs/DEPLOYMENT_TOPOLOGY.md`
- `RUNBOOK.md`

## Local development

ต้องมี Python 3.11+ และ FFmpeg/FFprobe ใน PATH

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:WORKER_ENABLED='false'
.\.venv\Scripts\python.exe main.py
```

เปิด `http://127.0.0.1:55501` ค่า local เริ่มต้นใช้ SQLite ใน `data/autosu.db`

Media runtime หนัก เช่น PyTorch, openai-whisper, transformers และ pythainlp ต้องติดตั้ง
ให้ตรงกับ model/accelerator ของเครื่อง; ห้ามถือว่า requirements base พิสูจน์ media pipeline แล้ว

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --check static/app.js
git diff --check
```

ชุด API contract ใช้ temp SQLite/storage และครอบคลุม auth rotation/password,
upload ownership/integrity/opacity, one-time upload claim, cancel/delete,
feature fail-closed และ PAT บน SQLite

Production acceptance ต้องเพิ่ม:

1. Browser screenshots อย่างน้อย 5 state ต่อ testcase
2. API request/response/timing ต่อ testcase
3. `pairs/<pair_id>__binding.json` ที่ request ID และ mode/text hash ตรงกัน
4. วิดีโอจริงที่ worker ทำเสร็จและตรวจด้วย ffprobe/frame
5. HTTPS certificate SAN, redirect, security headers และ loopback-only upstream

สถานะที่ยืนยันล่าสุด ณ `2026-08-06`: **PASS สำหรับ production scope ที่ทดสอบ**
บน release `aisub_20260806_010302` โดยใช้ model `small` และ English media fixture จริง
ผล paired Browser UI + API ผ่าน `85/85`, pair completeness/consistency `100%`,
critical errors `0`; remote media audit แยกผ่าน `40/40`. อ่านขอบเขต ข้อยกเว้น
และ attempt history ที่ `docs/PRODUCTION_ACCEPTANCE_20260806.md` ห้ามอนุมานว่า
ผลนี้รับรอง model/language อื่นที่ไม่ได้อยู่ในรอบทดสอบ

## Production deployment

Target topology:

```text
aisub.cutdee.com:443
  -> nginx
  -> 127.0.0.1:55502
  -> /opt/aisub-studio/current
  -> isolated SQLite in /var/lib and cache in /var/cache
```

ใช้ `env.prod.example` เป็น schema เท่านั้น สร้าง `AUTH_SECRET` ใหม่บน server และ chmod
`.env` เป็น 600 ห้าม copy secret เข้า Git/report/Notion

Deployment นี้แยกจาก legacy `freesub.cutdee.com` (`/opt/autosu-studio`, port 55501)
และห้ามแก้ production/dev เดิมเพื่อให้เว็บใหม่ทำงาน

เนื่องจาก VPS มี disk pressure และ venv media เดิมขนาดใหญ่ service unit ปัจจุบันออกแบบให้
เรียก Python runtime เดิมแบบ read-only ชั่วคราว แต่ code, data, DB, cache, service และ nginx
ของ AiSub แยกทั้งหมด ต้องย้ายเป็น dependency image/venv อิสระเมื่อคืน capacity แล้ว

ดูคำสั่ง deploy/rollback ที่ `RUNBOOK.md` และห้าม deploy หาก capacity gate ไม่ผ่าน

## Security invariants

- production start ไม่ได้ถ้า auth secret อ่อน, CORS/Trusted Hosts เป็น wildcard หรือเปิด feature ที่ fail-closed
- browser ส่ง absolute server path ไม่ได้
- upload id ผูก user, declaration, exact chunks และ SHA-256
- active job ต้อง cancel ก่อน delete
- password change ต้องยืนยัน current password
- bearer token ไม่อยู่ใน URL
- `.env`, access/refresh/API token และ provider key ไม่อยู่ใน artifact
- nginx upstream bind loopback เท่านั้นและไม่เปิด UFW port 55502

## Version

Application version: `2.0.0`. Deployment revision และ source SHA ต้องอ่านจาก
deployment manifest/paired evidence ของรอบนั้น ไม่อนุมานจาก version string อย่างเดียว
