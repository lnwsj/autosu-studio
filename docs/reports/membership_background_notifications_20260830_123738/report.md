# รายงานตรวจรับ: สมาชิก + ทำซับต่อหลังปิด Browser + แจ้งเตือน

วันที่ตรวจ: 2026-08-30 13:xx (เวลาไทย)  
ขอบเขต: checkout local `C:\Users\admin\Documents\codex\autosu-studio` และ server แยกข้อมูลที่ `http://127.0.0.1:45555/`

## ผลสรุป

ผล gate รอบสุดท้าย: **PASS_WITH_SCOPE_LIMITS**

- มีระบบสมาชิกพื้นฐานอยู่แล้ว และตรวจซ้ำได้จริง: register/login, session, `/api/auth/me`, `role=user`, `plan=free`, `status=active`
- เพิ่มงานคิวฝั่ง server ให้ไม่ผูกกับ tab/browser และเพิ่ม notification แบบบันทึกในฐานข้อมูล
- ปิด browser แล้วเปิดใหม่: session เดิมกลับมา, badge แจ้งเตือน `1`, panel แสดงงานที่เสร็จแล้ว และ toast แจ้งเตือน
- paired evidence ครบ `2/2`, consistency `100%`, checks `10/10`, critical errors รอบสุดท้าย `0`

## สิ่งที่ทำ

1. เพิ่มตาราง `notifications` แบบผูกกับ `user_id` พร้อม index สำหรับ unread/listing ใน [app/db.py](../../../app/db.py)
2. เพิ่ม service และ API:
   - `GET /api/notifications?limit=50`
   - `PATCH /api/notifications/{id}/read`
   - `POST /api/notifications/read-all`
   - จำกัดข้อมูลตาม user และ deduplicate terminal event เดิมของ job เดิม
3. ให้ `complete_job`, `fail_job`, `cancel_job` สร้าง notification ที่บันทึกถาวรใน [app/services/job_service.py](../../../app/services/job_service.py)
4. คง worker เป็น `daemon` thread ฝั่ง server ใน [app/workers/job_worker.py](../../../app/workers/job_worker.py) และเพิ่ม regression test ว่า queued job เสร็จได้โดยไม่มี browser connection
5. เพิ่มกระดิ่ง, unread badge, notification panel, mark read/all-read, polling 15 วินาที และ refresh เมื่อเปิดหน้าใน [static/index.html](../../../static/index.html), [static/app.js](../../../static/app.js), [static/app.css](../../../static/app.css)
6. แก้ refresh-token rotation ให้ browser เก็บ refresh token ตัวใหม่ใน [app/routers/auth.py](../../../app/routers/auth.py) และ `static/app.js`
7. ระหว่าง evidence พบหน้าแรก 500 จาก SQLite row adapter จึงแก้ mapper ใน [app/routers/gallery.py](../../../app/routers/gallery.py) แล้ว rerun

## Test matrix และหลักฐานคู่

| Testcase | UI evidence | API evidence | Pair | Verdict |
|---|---|---|---|---|
| TC01 สมาชิก: register/login session และ Settings แสดง account | [ภาพ TC01](screenshots/TC01_01_open_page.png), [ภาพสถานะบัญชี](screenshots/TC01_05_audio_ready_or_error.png) และไฟล์ภาพทั้งชุด | [request](api/TC01_membership/request.json), [response](api/TC01_membership/response.json), [timing](api/TC01_membership/timing.json) | [binding](pairs/TC01-membership-20260830__binding.json) | PASS |
| TC02 ปิด/เปิด browser แล้วแจ้งเตือนงานเสร็จยังอยู่ | [ภาพหลังเปิดใหม่](screenshots/TC02_01_open_page.png), [panel แจ้งเตือน](screenshots/TC02_05_audio_ready_or_error.png) และไฟล์ภาพทั้งชุด | [request](api/TC02_browser_reopen/request.json), [response](api/TC02_browser_reopen/response.json), [timing](api/TC02_browser_reopen/timing.json) | [binding](pairs/TC02-browser-reopen-20260830__binding.json) | PASS |

ชื่อ `audio_ready_or_error` เป็นชื่อ harness ที่กำหนดไว้; ใน TC02 ภาพนั้นแสดง notification-ready state ไม่ได้อ้างว่าได้ทดสอบ native audio output แล้ว

ผลรวมเครื่องมือ: [summary.json](summary.json), [test_matrix.json](test_matrix.json), [ภาพทั้งหมด](screenshots/), [API ทั้งหมด](api/), [logs](logs/)

## ผลทดสอบทางโค้ด

- `tests/test_notifications.py tests/test_auth_service.py tests/test_db_schema.py tests/test_uploads.py`: **29 passed**
- กลุ่ม regression ที่เหลือ (`contextvar`, engine redaction, placeholder, retention, settings, user token): **60 passed**
- รวม targeted tests: **89/89 passed**
- `node --check static/app.js`: exit 0
- `python -m compileall -q app`: exit 0
- มีเพียง warning เดิมของ Starlette/httpx ไม่ใช่ test failure
- รายละเอียด: [test_run.log](logs/test_run.log)

## RCA และ rerun

รอบแรกไม่ผ่านเพราะ `GET /api/gallery/recent` ได้ HTTP 500: mapper เรียก `.get()` กับ `sqlite3.Row` ซึ่งไม่มี method นี้  
แก้ด้วย `_row_value()` ที่รองรับทั้ง dict และ SQLite row และเติม isolated output fixture ให้ตรงชื่อที่ gallery ขอ แล้ว rerun browser + API + tests ผ่านทั้งหมด  
หลักฐาน: [rca_attempts.log](logs/rca_attempts.log)

## ขอบเขตที่ยังไม่ควรตีความเกินหลักฐาน

- รองรับกรณี **ปิด browser แต่ application server ยังทำงานอยู่**: worker อยู่ฝั่ง server และ job state/notification อยู่ใน DB
- ยังไม่ประกาศว่า resume ได้เมื่อ **หยุดหรือ restart server process ระหว่าง job กำลัง running**; startup recovery ปัจจุบันเปลี่ยน stale running เป็น error จึงต้องทำ durable worker/retry แยกถ้าต้องการระดับนั้น
- ไม่ได้รัน native Whisper/FFmpeg transcription ในรอบนี้ เพราะ environment ไม่มี package `whisper`; job/video/SRT ที่ใช้ใน browser เป็น isolated evidence fixture ดังนั้นยังไม่อ้าง PASS ว่าได้ไฟล์ซับจริงจากโมเดล
- สมาชิกเป็น basic account/role/plan เท่านั้น ยังไม่มี billing, subscription หรือ quota enforcement
- ไม่ได้ deploy ไปเครื่อง remote เพราะ SSH authentication ของรอบก่อนยังไม่สำเร็จ; local files เท่านั้นที่เปลี่ยนแปลง
- server log มี WinError 10054 เป็นระยะจาก browser ยกเลิก media range request ตอนปิดหน้า แต่ไม่กระทบ acceptance API และ Playwright console รอบสุดท้ายเป็น 0 errors/warnings

## การบันทึกงาน

สร้าง plan/activity ใน AI Full Dev project `autosu-studio` ก่อนเริ่ม และควรปิดงานด้วยผลรายงานชุดนี้หลังตรวจรับ
