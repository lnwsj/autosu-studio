# AiSub Studio architecture

## Runtime boundary

AiSub Studio เป็น FastAPI monolith หนึ่ง process พร้อม worker thread หนึ่งตัว และ SPA แบบ
vanilla JavaScript ที่ process เดียวกัน serve ออกมา nginx ทำหน้าที่ TLS, request limits,
body limit และ reverse proxy จาก `aisub.cutdee.com` ไป loopback `127.0.0.1:55502`

```text
Internet
  -> nginx :80/:443
     -> FastAPI 127.0.0.1:55502
        -> SQLite WAL /var/lib/aisub-studio/autosu.db
        -> uploads / outputs / previews
        -> JobWorker thread
           -> FFprobe / FFmpeg
           -> Whisper or Pathumma
           -> optional server-side spell-fix provider
```

## Request lifecycle

1. Middleware จำกัด rate ตาม client IP, ตรวจ trusted host/CORS และสร้าง `X-Request-ID`
2. Authenticated routes resolve user จาก access JWT หรือ hashed personal API token
3. Upload service resolve opaque UUID ภายใต้ user directory และตรวจ manifest
4. Job service บันทึก pending row; worker claim ด้วย conditional update
5. Worker เขียน progress/event และ output ภายใต้ `data/outputs/<user>/<job>`
6. Browser poll job API และ stream media ผ่าน owner-scoped endpoints

## Upload state machine

```text
init -> uploading -> complete -> claiming -> used
          |             |
          `-- abort     `-- one job only
```

Manifest เก็บ user ID, sanitized filename, declared size, chunk size/count และ SHA-256
ของแต่ละ chunk complete จะประกอบไฟล์แบบ temporary + atomic replace และยืนยันขนาดรวม
เท่ากับ declaration ห้าม client ระบุ filesystem path

## Job state machine

```text
pending -> running -> done
   |          |
   `----------+-> cancelled
              `-> error
```

Cancel เปลี่ยน state โดยคง row ให้ worker สังเกต Delete อนุญาตเฉพาะ terminal state
Rerun ใช้ input ของงานเจ้าของเดิมเมื่อ retention ยังไม่ลบไฟล์

## Data and isolation

Deployment แรกใช้ SQLite WAL เพราะเป็น single app process และต้องแยกจากฐาน `autosu`
เดิมบน VPS โดยสิ้นเชิง Directory mode ถูกควบคุมด้วย systemd `UMask=0077`

| Data | Path | Access |
|---|---|---|
| DB | `/var/lib/aisub-studio/autosu.db` | service read/write |
| Upload | `/var/lib/aisub-studio/uploads` | service read/write |
| Output | `/var/lib/aisub-studio/outputs` | service read/write |
| Normalize previews | `/var/lib/aisub-studio/previews` | owner-scoped API |
| Template previews | `/var/lib/aisub-studio/preview` | generated static media |
| Existing model weights | `/opt/autosu-studio/models` | temporary read-only share |
| Runtime cache | `/var/cache/aisub-studio` | independent read/write |

ถ้าขยายมากกว่าหนึ่ง process/host ต้องย้าย job claim ไป durable queue, ใช้ shared object
storage และ MySQL/Postgres ก่อน ห้ามเปิดหลาย worker กับ SQLite/filesystem เดิมโดยตรง

## Security boundary

- production validator บังคับ strong secret, explicit origin และ trusted host
- security headers: CSP, HSTS, frame deny, nosniff, referrer/permissions policy
- API error 500 ไม่คืน exception string
- gallery ต้อง explicit `is_public=1` และยังปิดใน production
- webhooks/realtime query token ปิดจนมี SSRF-safe delivery/one-time ticket
- server paths ไม่อยู่ใน JobOut, realtime snapshot หรือ webhook payload
- provider credentials อ่านจาก server environment เท่านั้น

## Health semantics

- `/healthz`: DB connectivity/liveness; ไม่ใช่ product acceptance
- `/readyz`: DB + FFmpeg + worker heartbeat + configured model gate
- paired UI+API report + real media output: หลักฐาน acceptance จริง

## Failure and recovery

Worker recovery เปลี่ยน running job ที่ stale เป็น error ตอน startup การ cleanup retention ทำทุก
15 นาทีและลบเฉพาะไฟล์ที่ resolve อยู่ใต้ upload/output roots โดยคง metadata ของ job

Backup/rollback เปลี่ยน release directory/current source และ systemd/nginx configuration
แต่ database/data ต้อง backup แยกก่อน mutation ทุกครั้ง ดู `RUNBOOK.md`
