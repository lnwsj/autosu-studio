# รายงานศึกษาระบบ AutoSu Studio / AiSub Studio

อัปเดต: 2026-08-05
Project ID: `autosu-studio`
Production target: `https://aisub.cutdee.com`
Source branch: `codex/aisub-production-20260805`

## ขอบเขตที่ตรวจ

ตรวจ entrypoint, FastAPI routers, authentication, upload/job lifecycle, worker,
subtitle/normalize engines, SQLite/MySQL adapter, static web, deployment files,
เอกสารเดิม และ runtime บน `157.85.107.40` แยกจากกันก่อนแก้ไข

## สถาปัตยกรรมที่ยืนยันจากโค้ด

```text
Browser SPA (HTML/CSS/vanilla JS)
        |
        | HTTPS + Bearer token + X-Request-ID
        v
nginx aisub.cutdee.com
        |
        | 127.0.0.1:55502
        v
FastAPI process
  |-- Auth / upload / jobs / normalize / dashboard APIs
  |-- SQLite WAL database (isolated AiSub deployment)
  |-- manifest-backed upload storage
  `-- one in-process media worker
          |-- FFmpeg / FFprobe
          |-- Whisper or Pathumma ASR
          `-- subtitle burn / normalize output
```

Runtime เป็น single-process/single-worker โดยตั้งใจ ไม่ใช่ distributed queue
ดังนั้น SQLite WAL เหมาะกับ deployment แรกที่แยกข้อมูลออกจากระบบเดิม แต่ห้ามเพิ่ม
หลาย app workers โดยไม่ย้าย queue และฐานข้อมูลก่อน

## ปัญหาหลักของระบบเดิมและผลแก้

| ระดับ | หลักฐานจากระบบเดิม | ผลกระทบ | การแก้ในเว็บใหม่ |
|---|---|---|---|
| Critical | env production ใช้ `APP_AUTH_SECRET` แต่ Settings เดิมอ่านคนละชื่อ | JWT อาจใช้ secret ค่าเริ่มต้น | รองรับ alias เดิม/ใหม่และ fail-fast เมื่อ production secret อ่อน |
| Critical | upload init เชื่อขนาดจาก client แต่ chunk/complete ไม่ตรวจยอดจริง | bypass 500 MiB และเขียนไฟล์เกินกำหนด | manifest ผูก owner/size/chunk/hash และตรวจไฟล์ประกอบจริง |
| Critical | `POST /api/jobs` รับ absolute `input_path` จาก browser | อ่านไฟล์ arbitrary บน server | รับเฉพาะ opaque `upload_id` ที่ complete และเป็นเจ้าของ |
| Critical | เลือกไฟล์แล้ว complete สร้างงานทันที | ผู้ใช้ยังไม่ได้ตรวจ style/settings | complete คืน upload metadata เท่านั้น งานเริ่มเมื่อกด Submit |
| Critical | guest ใช้ media pipeline และ webhook รับ URL ภายนอก | abuse/SSRF | guest, gallery, webhook และ query-token realtime fail-closed ใน production |
| High | refresh หมุน token แต่ response ไม่คืน refresh token ใหม่ | session หลุดหลัง refresh ครั้งต่อไป | response คืน token pair ใหม่และ old token ใช้ซ้ำไม่ได้ |
| High | PATCH profile เปลี่ยน password โดยไม่ยืนยันรหัสเดิม | account takeover เมื่อ access token รั่ว | แยก `/change-password` และบังคับ current password |
| High | cancel ใน UI ถูก override เป็น delete; backend ไม่มี cancel route | ลบ row ก่อน worker เห็นสถานะ | `POST /cancel` แยกจาก `DELETE`; active job ต้อง cancel ก่อน |
| High | normalize preview คืน `file://` path ของ VPS | browser เปิด preview ไม่ได้และ path รั่ว | คืน authenticated `preview_url` และ stream MP4 ผ่าน API |
| High | worker มี local `import json` ทำให้ normalize settings ตกเป็น `{}` | setting ที่ผู้ใช้เลือกไม่ถูกใช้ | import อยู่ระดับ module และเพิ่ม integration contract |
| High | worker scan แล้ว kill FFmpeg process ที่ไม่ใช่ลูกตัวเอง | กระทบแอปอื่นบน VPS | ปิด process-wide kill; cleanup ต้องอิง owned process handle เท่านั้น |
| High | SQLite routes หลายตัวใช้ `%s` ตรง ๆ | API token/normalize/auth พังบน default DB | ใช้ `?` ทั้งหมดและให้ adapter แปลงเมื่อเป็น MySQL |
| High | settings dataclass ใช้ `slots=True` แต่ service อ่าน `__dict__` | Settings API 500 | ใช้ `dataclasses.asdict` และเก็บไฟล์ใต้ data path |
| High | job/gallery/WebSocket คืน absolute paths | เปิดเผย topology ของ server | API job คืน basename และ media ผ่าน owner-scoped endpoints |
| High | ทุกงานที่เสร็จถูก gallery แสดงอัตโนมัติ | privacy breach | เพิ่ม `is_public` default 0 และปิด gallery ใน production |
| Medium | health เดิมตรวจ DB อย่างเดียว | health 200 ไม่ได้แปลว่า media พร้อม | เพิ่ม `/readyz` ตรวจ DB, FFmpeg, worker heartbeat และ model gate |
| Medium | retention config ไม่มี consumer | disk โตต่อเนื่อง | worker ลบ media ที่หมดอายุตาม config โดยคง job metadata |
| Critical | engine อ่าน `WHISPER_MODELS_DIR` แต่ยัง hard-code model root ใต้ release | service แบบ read-only จะพยายามสร้าง/download model ซ้ำ | engine และ cache key ใช้ configured model root; readiness ตรวจ package, CUDA และ checkpoint |
| High | API เคยประกาศทุก checkpoint ที่พบ แม้ยังไม่ผ่าน real-media acceptance | ผู้ใช้อาจเลือกโมเดลที่ติดตั้งแต่ยังไม่ยืนยันว่าใช้งานได้จริง | production บังคับ `SUBTITLE_MODEL_ALLOWLIST`; รอบแรกเปิดเฉพาะ `small` และต้องผ่าน paired production run ก่อนประกาศ PASS |
| High | UI capability กับ engine เคยใช้คนละ environment gate สำหรับ spell-fix | การเพิ่ม provider key ภายหลังอาจทำให้ engine เรียก provider ทั้งที่ UI รายงานว่าปิด | รวม `SPELLFIX_ENABLED`/legacy alias และ API-key aliases เป็น typed gate เดียว; production ตั้งทั้ง current และ legacy flag เป็น `false` |
| High | worker เขียน heartbeat เฉพาะก่อน/หลังงาน | `/readyz` ล้มระหว่างงานยาวทั้งที่ worker ปกติ | heartbeat pump แยกเขียนทุก 5 วินาทีตลอดการประมวลผล |
| High | dashboard ใช้ `.get()` กับ `sqlite3.Row` | `/api/dashboard/recent` ตอบ 500 | แปลง row เป็น dict และเพิ่ม regression contract |
| Medium | job event/progress เก็บ absolute FFmpeg paths | UI/API เปิดเผย path ภายใน | redact app/data/upload/output roots ก่อนบันทึกและก่อน serialize |

## สัญญา workflow ใหม่

### Subtitle

1. `POST /api/uploads/init` ด้วยชื่อและขนาดจริง
2. ส่ง chunk ทุกชิ้นตามขนาดที่ server กำหนด
3. `POST /api/uploads/{upload_id}/complete`
4. ตรวจ style, language, model และ preflight ใน UI
5. ผู้ใช้กดเริ่ม แล้ว `POST /api/jobs` ด้วย `{upload_id, settings}`
6. UI poll `GET /api/jobs/{job_id}` ด้วย bearer header
7. ดู input/output ผ่าน `/input` และ `/output/{name}` โดยไม่เห็น filesystem path

### Normalize

ใช้ upload contract เดียวกัน จากนั้น probe/preview/run ด้วย `upload_id` เท่านั้น
preview มีอายุเป็นไฟล์ owner-scoped และ browser ดาวน์โหลดผ่าน bearer request

## ขอบเขตที่ตั้งใจปิด

- Guest login, public gallery, webhook และ WebSocket query-token ไม่เปิดใน production
- Re-burn ตอบ `501 reburn_not_available` จนกว่าจะมี path ที่ใช้ cue เดิมจริงโดยไม่ทำ ASR ซ้ำ
- Provider spell-fix ปิดเป็นค่าเริ่มต้น; เปิดได้เมื่อมี server-side key และทดสอบ provider จริง
- Deployment แรกใช้ SQLite WAL และ app process เดียว ถ้าต้อง scale ให้ย้ายไป DB/queue แยกก่อน

## Runtime VPS ที่พบก่อน deploy

- DNS `aisub.cutdee.com` ชี้ `157.85.107.40` ถูกต้อง
- HTTP/HTTPS เดิมตกไปคนละแอป และ HTTPS ส่ง certificate ของ `autocut.cutdee.com`
- ระบบ AutoSu เดิมอยู่ `freesub.cutdee.com` port `55501`; deployment ใหม่นี้ไม่เขียนทับ
- port ใหม่ `127.0.0.1:55502` ผ่านการตรวจว่าไม่มี listener/reference ก่อนเลือก
- disk เคยถูกงาน `auto-cut-live` เติมจนเหลือน้อยกว่า 6 GiB; หลัง scoped pip-cache cleanup
  และงานอื่นเปลี่ยนสถานะ พื้นที่ว่างแกว่งระหว่างประมาณ 19–75 GB จึงยังเป็น volatile capacity gate
- model weights และ Python media runtime เดิมอ่านร่วมแบบ read-only ได้ แต่ code/data/DB/cache แยก
- GPU 6 GB ถูก service อื่นใช้แบบเปลี่ยนตลอด; real-media gate ต้องตรวจ headroom สดและห้ามหยุด
  `ollama`, dubbing, ASC หรือ service อื่นโดยไม่ได้รับอำนาจ

## หลักฐานทดสอบ

Unit และ integration contract ล่าสุด: `44 passed`. Local sealed contract run ที่
`docs/reports/aisub_local_harness_sealed_rerun_20260806_011636/` ผ่าน `80/80`,
pair completeness/consistency `100%`; subtitle local จบ error ตาม environment ที่ไม่มี Torch
จึงเป็น contract evidence ไม่ใช่ media-success claim

Production final run ที่ `docs/reports/aisub_production_final_20260806_011945/` ใช้
`https://aisub.cutdee.com`, model `small`, language `en` และกำหนด
`expect_media_success=true`. ผลรวมผ่าน `85/85`, pair completeness/consistency `100%`,
critical errors `0`, มี screenshot จริง 20 ภาพ และ API request/response/timing 47/47/47 record
ที่ request ID ตรงกันทั้งหมด

Independent remote-media audit ผ่าน `40/40`, ตรวจ subtitle/normalize jobs ที่ terminal `done`,
remote/local hash ตรง 6/6, ffprobe ได้ H.264/AAC 720x1280 ระยะ 12.5 วินาที,
ตรวจเฟรม subtitle burn จริง และ normalize output วัดได้ `-16.02 LUFS`. รายละเอียด ขอบเขต
attempt history และ operational notes อยู่ที่ `docs/PRODUCTION_ACCEPTANCE_20260806.md`
