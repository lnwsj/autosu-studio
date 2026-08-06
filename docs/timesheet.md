# Timesheet

## 2026-08-05 — AiSub production rebuild

- Analyze: ตรวจ Git identity, source architecture, frontend/API contracts, Notion rules และ live VPS
- Plan: เลือก isolated service `aisub-studio`, loopback 55502, SQLite WAL, paired evidence gate
- Execute: แก้ auth/upload/jobs/normalize/security/retention, สร้าง responsive web และ deploy configs
- Test checkpoint: unit/integration `39 passed`; browser/live media ยังต้องบันทึกใน run report
- Capacity RCA: external `auto-cut-live` pip writer เติม disk; ล้างเฉพาะ recoverable sj88 pip cacheและคืน 10.66GB
- Closeout: อัปเดตบรรทัดนี้ด้วย production report/Notion/AI Full Dev ก่อนจบรอบ
