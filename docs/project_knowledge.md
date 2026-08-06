# Project knowledge — AutoSu Studio

Project ID: `autosu-studio`  
Production site: `https://aisub.cutdee.com`

## Durable decisions

- เว็บใหม่แยก service/port/code/data/DB/cache/nginx/certificate จาก `freesub.cutdee.com`
- upload contract ใช้ opaque owner-scoped ID และ explicit submit เท่านั้น
- production feature flags guest/gallery/webhooks/query-token realtime เป็น false และ validator fail-fast
- deployment แรกเป็น single FastAPI process + worker + SQLite WAL
- model weights และ heavy Python runtime เดิมใช้ร่วม read-only ชั่วคราวเพราะ capacity; ต้องแยกเมื่อมีพื้นที่
- production acceptance ต้องจับคู่ UI/API ด้วย pair_id และทดสอบวิดีโอจริง
- provider spell-fix เป็น server-side opt-in; ไม่มี key ต้องแยกจาก core subtitle PASS

## Known operational risks

- Certbot account ไม่มี contact email
- VPS ใช้ร่วมหลาย media workloads; ต้องวัด disk/writer ก่อน deploy/run ทุกครั้ง
- shared heavy venv เป็น transitional dependency coupling ไม่ใช่ target architecture ระยะยาว
- re-burn ถูกปิดจนกว่าจะใช้ cue เดิมจริงโดยไม่ทำ ASR ซ้ำ
