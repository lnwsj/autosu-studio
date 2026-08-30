# AutoSu Studio — รายงานศึกษาโปรแกรมอย่างละเอียด

สถานะรอบนี้: **FAIL / NOT RELEASED**

รายงานนี้เป็นหลักฐานจาก source ปัจจุบันใน checkout, local runtime, browser UI และ API ที่จับคู่ด้วย `pair_id=TC01-core-20260810` ไม่ใช่การยืนยันว่าโปรแกรมผ่านทั้งระบบ

## 1. ขอบเขตและแหล่งอ้างอิง

- Project: `autosu-studio`
- Repo root: `C:\Users\admin\Documents\codex\autosu-studio`
- Branch/HEAD ตอนตรวจ: `64gb` / `da75fc9340278bec71b2a31f01534d48ae5b8307`
- Local runtime: `http://127.0.0.1:55517`
- Isolated data root: `C:\Users\admin\AppData\Local\Temp\autosu-study-20260810`
- Notion operating rules ที่ใช้เป็นรูปแบบอ้างอิง: [Second Brain Operating Rules](https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba)
- Current worktree มีการแก้ไขเดิมของผู้ใช้ 37 รายการ; รอบนี้ไม่แก้ source และไม่ล้าง dirty worktree

## 2. โปรแกรมทำอะไรและโครงสร้างหลัก

จาก `README.md`, `MODES.md` และ source ปัจจุบัน AutoSu Studio เป็นเว็บแอปสำหรับรับวิดีโอ เลือก template/mode สร้าง subtitle แล้ว burn ลง output video

ลำดับการทำงานที่ source แสดง:

1. `app/main.py:70-91` เตรียม schema, stale-job recovery, retention และเริ่ม `JobWorker` ใน lifespan; `app/main.py:166-178` รวม router หลัก
2. `static/app.js:489-545` เริ่ม chunked upload; backend `app/routers/uploads.py:53-210` ทำ init/chunk/complete
3. `app/services/job_service.py:60-89` สร้าง job สถานะ `pending` หลัง complete สำเร็จ
4. `app/services/job_service.py:312-385` claim job, update progress และ complete/fail state
5. `app/workers/job_worker.py:282-385` layer settings, เรียก engine, รองรับ cancel check, เก็บ output และ mark done
6. `static/app.js:817-934` ใช้ WebSocket แล้ว fallback เป็น SSE; backend SSE อยู่ `app/routers/jobs.py:346-435`

องค์ประกอบที่ตรวจพบจาก source: FastAPI, vanilla HTML/CSS/JavaScript ไม่มี frontend build step, DB layer ที่รองรับ SQLite/MySQL, worker thread, FFmpeg/ffprobe, Whisper/ASR path, MiniMax/AI-polish path, REST auth/PAT และ gallery/preview

## 3. วิธีตรวจและหลักฐาน

รอบตรวจใช้ loop: Analyze -> Plan -> Execute -> Test(UI+API together) -> Evaluate

- สร้าง MP4 จริงจาก FFmpeg: 16,648 bytes, SHA-256 `65CCC27FD60157BEBF8CEDF8C36EC4317294DFFD3231211E883DCB39A4494413`
- Browser เปิดแอป, guest auth, ไป New Job, เลือกไฟล์จริง และเก็บ screenshot ครบ 5 สถานะ
- API ใช้ `X-Request-ID=TC01-core-20260810`; request/response ที่สังเกตได้ถูก redacted ไม่เก็บ JWT
- Pair binding: [TC01 binding](pairs/TC01-core-20260810__binding.json)
- Test matrix: [test_matrix.json](test_matrix.json)
- Summary machine-readable: [summary.json](summary.json)

## 4. ผล paired testcase

### TC01 — Guest -> New Job -> real MP4 -> result/runtime

- UI screenshot ครบ 5/5: open page, input ready, click/generate state, result state, audio-ready-or-error state
- `POST /api/uploads/init`: HTTP 200, 29 ms
- `POST /api/uploads/{upload_id}/chunk?index=0`: HTTP 200, 13 ms; binary body 16,648 bytes; body hash ตรงกับ fixture
- `POST /api/uploads/{upload_id}/complete`: **ไม่ได้ถูกส่ง** เพราะ browser-side `collectSettings()` throw ก่อน
- My Jobs หลังความผิดพลาด: “No jobs yet”; จึงไม่มี job id, worker run, subtitle result หรือ audio/output ที่พิสูจน์ได้
- Runtime API: HTTP 200, 1,134 ms; `ffmpeg_ok=true`, `cuda_available=true`, `engine_mode=accuracy`, `engine_version=0.1.0`
- API evidence: [api/](api/)

ผล gate:

| Gate | ผล |
|---|---:|
| UI screenshots | 5/5 |
| API minimum files | 3/3 |
| Job-flow pair completeness | 80% — FAIL |
| Pair consistency for observed request id/mode/input hash | 100% |
| Checks | 11/12 |
| Critical errors | 1 |
| Overall testcase | **FAIL** |

กติกา “pair ไม่ครบให้ FAIL” จึงถูกใช้ แม้ screenshot และ API ของขั้นที่ไปถึงจะจับคู่ได้

## 5. RCA หลัก

### F-UI-001 — Critical: New Job พังเมื่อเลือกไฟล์จริง

หลักฐานตรง:

- `static/index.html:353-400` มี mode radio และระบุว่า AI polish always on แต่ไม่มี element `#opt-spellfix`
- `static/app.js:547-556` ยังทำ `$('#opt-spellfix').checked`
- `static/app.js:442` เรียก preflight หลังเพิ่มไฟล์ และ `static/app.js:489-545` เรียก `collectSettings()` ก่อน complete
- `logs/browser_console.log` บันทึก `TypeError: Cannot read properties of null (reading 'checked')` ที่บรรทัด 555 และ 644
- `api/upload_complete_request.json` ระบุอย่างชัดเจนว่า request ไม่ถูกส่ง

Root cause class: **code**

ผลกระทบ: flow จริงหยุดก่อนสร้าง job จึงห้ามสรุปว่า ASR, spell-fix, subtitle burn, audio-ready หรือ download ผ่าน

แนวแก้ขั้นต่ำที่ต้องทำก่อน rerun: ทำ `collectSettings()` ให้สอดคล้องกับสัญญา “AI polish always on” โดยลบ stale DOM dereference หรือใช้ค่า compatibility ที่ไม่อ่าน element ที่ไม่มีอยู่ แล้วเพิ่ม browser regression ที่ยืนยันว่า complete ได้ request และได้ `job_id`

## 6. Findings จาก source/API contract ที่ต้องแก้หรือยืนยันเพิ่ม

1. **High — Cancel contract drift**: frontend `static/app.js:1187-1199` เรียก `POST /api/jobs/{id}/cancel`; jobs router มี `DELETE /{job_id}` ที่ `app/routers/jobs.py:301-319` แต่ไม่พบ POST cancel route แม้ service จะมี `cancel_job()`; local probe ได้ 404
2. **High — Realtime auth mismatch**: frontend สร้าง WS query token ที่ `static/app.js:825` และ SSE query token ที่ `static/app.js:918`; backend SSE `app/routers/jobs.py:346-375` รับ Bearer header เท่านั้น ขณะที่ WS `app/routers/ws.py:1-47` รับ JWT ใน `?token=`; query-token SSE probe ได้ 401 และ WS token อาจเข้า URL/log/referrer surface
3. **High — Settings secret-storage contract**: `MODES.md` ระบุ encrypted-at-rest แต่ `app/core/autosu_settings.py:231-260` ใช้ `path.write_text(json.dumps(...))`; ต้องยืนยัน/แก้ implementation หรือแก้เอกสารก่อนรับรองความปลอดภัย
4. **High — Password change**: `app/routers/auth.py:95-127` เมื่อ verify old password ด้วยค่าว่างไม่ผ่าน จะ fallback ไป hash password ใหม่โดยตรง; authenticated session จึงเปลี่ยน password ได้โดยไม่มี current-password proof
5. **High — Public Gallery privacy**: `app/routers/gallery.py:94-164` คืน `output_paths` ใน public detail และ public download ไม่ใช้ auth; ต้องมี privacy decision ชัดเจนและไม่ควรส่ง absolute server path หากไม่จำเป็น
6. **Medium — Runtime UI mismatch**: API คืน `engine_mode` แต่ `static/app.js:1296-1300` อ่าน `rt.model_loaded`; screenshot Settings จึงมี Model ว่าง แม้ runtime API สำเร็จ
7. **Medium — PAT prefix drift**: shared generator ใช้ `autosu_` แต่ `app/routers/api_tokens.py:49-85` สร้าง `asu_`; resolver รองรับทั้งสอง แต่ contract/documentation ไม่เป็นหนึ่งเดียว

รายการเหล่านี้เป็นผลจาก source/contract inspection และ targeted local probes; ไม่ใช่การบอกว่ามีการแก้แล้ว

## 7. Automated/runtime checks

- `python -m pytest -q`: **83 passed, 0 failed, 1 warning** — เป็น green ของ automated suite เท่านั้น ไม่ใช่ end-to-end release pass
- Python compileall: PASS
- Node syntax check `static/app.js`, `static/i18n.js`: PASS
- `/healthz`: HTTP 200, `db_ok=true`
- `/version`: HTTP 200, `0.1.0`
- `/api/openapi.json`: HTTP 200
- `/api/gallery/recent?limit=1&offset=0`: HTTP 200, isolated data root ไม่มี job
- FFmpeg 7.1.1 และ `nvidia-smi` ตรวจพบ local runtime; รายละเอียดอยู่ใน runtime log

รายละเอียด test output: [logs/pytest.log](logs/pytest.log)

## 8. Attempt history และ next step

Attempt 1 จบที่ FAIL จาก browser TypeError ก่อน complete. RCA และ corrective plan ถูกบันทึกใน AI Full Dev debug item `2429` และใน pair/report artifacts

ต่อไปต้องทำตามลำดับนี้:

1. แก้ F-UI-001 แบบเล็กที่สุด
2. เพิ่ม/รัน regression ที่ยืนยัน UI screenshot + API init/chunk/complete + pair binding
3. ทดสอบ job worker จริงจนได้ result/audio หรือ error ที่มีหลักฐานทั้งคู่
4. แก้/ตัดสินใจ findings ด้าน auth, realtime, secret storage, gallery และ cancel
5. สร้าง packaged build แล้ว rerun matrix กับ artifact เดียวกันก่อนพิจารณา PASS

จนกว่าจะทำครบ ผมไม่ประกาศ PASS

