# Debug / RCA registry

ไฟล์นี้เก็บ root cause และ corrective action เท่านั้น ห้ามใส่ password, token, provider key,
cookie, raw `.env` หรือข้อมูลผู้ใช้

| Date | Severity | Symptom | Root cause | Corrective action | Verification |
|---|---|---|---|---|---|
| 2026-08-05 | Critical | aisub HTTP/HTTPS เปิดผิดแอปและ cert ผิด SAN | ไม่มี dedicated nginx vhost/cert | สร้าง isolated bootstrap/final vhost + new cert | pending production report |
| 2026-08-05 | Critical | disk ลดเร็วถึง 98% | external pip process ใน `/opt/auto-cut-live/models` | writer จบเอง; purge เฉพาะ sj88 pip cache | คืน 10,665,127,936 allocated bytes; legacy health 200 |
| 2026-08-05 | Critical | client ส่ง raw path/upload bypass | legacy API ไม่มี manifest/ownership/exact-size checks | owner manifest + opaque ID + one-time claim | API integration tests pass |
| 2026-08-05 | High | change-password ตอบ 401 ถูกเสมอ | `_user_by_id` ไม่ select password hash | select hash and verify current credential | targeted integration pass |
| 2026-08-05 | High | corrupted upload ให้ 500 บน Windows | unlink temp ขณะ handle ยังเปิด | cleanup after context closes | integrity test returns controlled conflict |
| 2026-08-05 | High | PAT list 500 บน SQLite | ใช้ `.get` กับ sqlite Row และ revoke ไม่ commit | normalize dict + transaction | SQLite PAT contract pass |
