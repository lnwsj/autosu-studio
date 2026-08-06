# AiSub Studio visual direction

## เป้าหมาย

หน้า Create เป็นงานหลัก: ผู้ใช้เห็นลำดับ Upload → Style → Settings → Review
ในหน้าจอเดียว โดยไม่มี side effect ก่อนกดปุ่มเริ่ม ใช้พื้นสี neutral เข้ม, accent
เหลืองอุ่น, typography ชัด และลดองค์ประกอบตกแต่งที่ไม่ช่วยตัดสินใจ

## Visual references

- `aisub-create-desktop-concept.png`
- `aisub-create-mobile-concept.png`

ภาพ concept ใช้เพื่อกำหนด hierarchy, spacing, color และ responsive behavior เท่านั้น
ข้อความใน implementation ต้องมาจาก HTML/i18n ที่สะกดถูก ไม่คัดลอกข้อความเพี้ยนจากภาพ
ชื่อ `AutoSu Studio` ใน concept เป็นชื่อฐานเดิม; production UI ใช้แบรนด์ `AiSub Studio`.

## Required behavior

- Desktop: nav หลัก Dashboard / Create / Jobs / Settings; Create content ไม่ล้น 1440px
- Mobile 390×844: menu เปิด/ปิดได้, ไม่มี horizontal overflow, touch target อย่างน้อย 44px
- Mode switch Subtitle / Normalize เปลี่ยน form และ API contract จริง
- เลือกไฟล์ไม่ upload/สร้างงานเอง
- ปุ่ม Start disabled จน upload complete และ required settings พร้อม
- ทุก async state มี visible status, error และ retry ที่ keyboard เข้าถึงได้
- สี foreground/background ต้องผ่าน WCAG AA สำหรับ normal text

## Fidelity ledger

| จุดเทียบ | Concept | Code-native target |
|---|---|---|
| Header | brand ซ้าย, nav กลาง, user controls ขวา | โครงสร้างเดียวกันและยุบเป็น menu บน mobile |
| Create hierarchy | step rail + main upload + side summary | รักษา Upload/Style/Settings/Review ตามลำดับ |
| Accent | warm yellow เฉพาะ action/selected state | ห้ามใช้ accent เป็นพื้นที่ใหญ่หรือข้อความยาว |
| Cards | border บาง, radius กลาง, shadow ต่ำ | state hover/focus/selected ต้องแยกชัด |
| Primary action | อยู่ท้าย review และบอกผลที่จะเกิด | ไม่เริ่มจาก file select/drop |
| Mobile | one-column, sticky-safe controls | ไม่มี overlay บัง field และไม่มี overflow |

## Verified implementation

- Desktop 1440×1000 และ mobile 390×844 ถูกจับจาก browser จริงใน
  `docs/reports/aisub_local_rerun_20260805_234700/screenshots/`
- รอบดังกล่าวยืนยัน mode switch, wizard upload state, normalize result, responsive settings,
  ไม่มี horizontal clipping และ paired API consistency 100%
