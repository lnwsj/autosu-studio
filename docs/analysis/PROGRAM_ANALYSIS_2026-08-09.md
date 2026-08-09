# AutoSu Studio — Deep Analysis & Roadmap
**Date:** 2026-08-09  
**Codebase:** 11,273 LoC Python (app) + 3,393 LoC JS (static)  
**Live:** freesub.cutdee.com (free) + vipsub.cutdee.com (VIP) + codehub.sj88ai.com

---

## TL;DR

ฐานแข็งแรง — 14 features หลักครบ, deployment 2 servers ทำงานจริง, E2E tests ผ่าน. **แต่ยังขาด 3 อย่างใหญ่ๆ ที่ทำให้ "รู้สึก premium" และ "จ่ายเงินได้"**:

1. **Search/Filter/Tags** — ตอนนี้ user มี job 50 อัน หาไม่เจอเลย
2. **Notifications** — job เสร็จแล้ว user ไม่รู้ (ต้อง refresh เอง)
3. **AI Suggestions** — มี template picker แล้ว แต่ไม่มี "AI ช่วยเลือก template / ปรับแต่ง / แปลภาษา"

---

## 1. CURRENT STATE (มีอะไรแล้ว)

### ✅ Core features
| Feature | Status | Where |
|---|---|---|
| Auth (register/login/guest/refresh) | ✅ | auth.py |
| Jobs (CRUD + retry-phase + bulk-delete) | ✅ | jobs/crud.py |
| Subtitle cues editor (text/split/merge) | ✅ | jobs/cues.py + EditCuesPage |
| Auto-save drafts (localStorage) | ✅ | app.js + index.html |
| WebSocket real-time progress + SSE fallback | ✅ | ws.py + jobs/sse.py |
| Per-phase retry (transcribe/burn/all) | ✅ | jobs/crud.py |
| 22 subtitle templates | ✅ | autosu_settings.py |
| Template preview (PNG) | ✅ | preview.py |
| AI template suggester (M3 heuristic) | ✅ | autosu.py |
| Timeline Studio (batch 5 clips) | ✅ | timeline/* |
| Normalize (with remove-silence) | ✅ | normalize.py |
| Settings (profile + defaults) | ✅ | settings UI + autosu.py |
| Dashboard (stats + recent + admin) | ✅ | dashboard.py |
| Public gallery + showcase | ✅ | gallery.py |
| API tokens + code snippets (curl/py/js) | ✅ | api_tokens.py + dev UI |
| Karaoke mode (BlazeFace head detection) | ✅ | head_detector.py |

### ✅ Infra / observability
- MySQL (prod) + SQLite (VIP) — both work
- Pathumma (Thai Whisper large-v3) loaded as cache
- ffmpeg CUDA acceleration
- WebSocket pub-sub for live progress
- 5 committers, 6 E2E tests, 3 E2E report screenshots

### ✅ UX polish
- 21 subtitle styles landing hero
- Empty states (no jobs, no cues)
- Dark mode toggle
- Thai/English bilingual labels (data-i18n, 56 keys)
- Rate limit pill in nav
- Public gallery (no signup)

---

## 2. GAPS — แยกเป็น 3 กลุ่ม

### 🅰️ USER PAIN POINTS (ขาดแล้ว user เจ็บ)

#### A1. **No search/filter/tags on jobs** — 🔥 CRITICAL
ตอนนี้ jobs list แสดง "ทั้งหมด" ไม่กรองได้. user ที่มี 30+ jobs จะหาไม่เจอเลย.
```js
// static/js/09-jobs-list.js — current: ไม่มี search bar
// gap: input[type=search] + filter by status (pending/done/error) + sort by date/size
```
**Fix:** 30 LoC frontend + 1 endpoint param `?q=&status=&sort=`

#### A2. **No notifications when job completes** — 🔥 CRITICAL
Job ใช้เวลา 60-90s, user กด tab อื่นไปแล้ว — จะกลับมารู้ได้ยังไง?
- ตอนนี้: ต้อง refresh หน้าเอง
- ควรมี: Browser Push Notification + Toast ใน tab + email (optional)

**Fix:** Service Worker + `Notification.requestPermission()` + system tray icon

#### A3. **No batch operations** — HIGH
User มี 5 jobs done, อยาก download ทั้งหมด → ต้องกดทีละอัน
- มี `/api/jobs/download/bulk` แล้ว แต่ UI ไม่มี checkbox + "Download all" button
**Fix:** 25 LoC frontend (multi-select + bulk action bar)

#### A4. **No video preview in job detail** — HIGH
Job detail มี metadata + cues list แต่ไม่มี `<video>` element. user อยาก "ดูว่า burn แล้วเป็นยังไง" ต้อง download มาดู
**Fix:** Add `<video controls>` in job detail panel (use existing output_paths)

#### A5. **No "Recent templates" / "Favorites"** — MEDIUM
22 templates เยอะมาก, user เจอ 3 อันที่ชอบซ้ำๆ แต่ต้อง scroll หาใหม่ทุกครั้ง
**Fix:** Pin/favorite + 1 new column in DB

#### A6. **No "Recently used" / "Smart defaults"** — MEDIUM
ทุกครั้งที่สร้าง job ใหม่ user ต้องเลือก model, language, template ใหม่ทั้งหมด
- มี "Save as default" แล้ว แต่ไม่มี "Last used settings"
**Fix:** Show "Last 3 settings" as quick presets on New Job page

#### A7. **No keyboard shortcuts** — MEDIUM
Power user อยากกด `Cmd+Enter` submit, `Cmd+S` save, `?` show shortcut modal
- NewJob + Editor ไม่มี keyboard handling
**Fix:** 1 global keydown listener + show shortcut modal

#### A8. **No "Clone job"** — MEDIUM
User ชอบ settings ของ job นี้ อยากสร้างใหม่ด้วย video อื่น → ต้อง re-fill ทุกอย่าง
**Fix:** "Clone" button on job detail (uses same settings)

---

### 🅱️ BUSINESS MODEL (จ่ายเงินไม่ได้เพราะขาดอันนี้)

#### B1. **No real payment integration** — 🔥 CRITICAL
ตอนนี้ plan = "free" หรือ "pro" แต่ไม่มีทาง upgrade! ไม่มี Stripe / PayPal / PromptPay
- มี `UserUpdate` API แต่ไม่มี "upgrade plan" endpoint
**Fix:** Stripe Checkout (5 LoC) + `/api/billing/checkout` + `/api/billing/webhook`

#### B2. **No "Pro features" gate** — CRITICAL
ทุก feature เปิดหมด. ไม่มี:
- Higher rate limit (free: 20/day, pro: unlimited)
- 4K output (free: 1080p, pro: 4K)
- Priority queue (free: standard, pro: fast)
- Custom fonts (pro only)
- Watermark removal (free: with watermark, pro: clean)

**Fix:** 1 settings check `if user.plan == 'pro'` กระจายไป 4 endpoints

#### B3. **No "Team" / "Org" plan** — STRATEGIC
Pro แค่คนเดียว. ถ้ามี Team plan ($29/mo for 5 seats) → 10x revenue
**Fix:** New table `team_members` + invite-by-email

#### B4. **No usage analytics for user** — MEDIUM
"คุณใช้ไป 12/20 clips วันนี้, จะ reset ตี 2" — แค่นี้พอ
- มี rate limit pill แต่ไม่มี usage chart

**Fix:** Add `<canvas>` usage-by-day chart to dashboard (15 LoC)

#### B5. **No "Pro trial"** — MEDIUM
ให้ user ลอง Pro ฟรี 7 วัน → conversion rate 20-30%
**Fix:** `pro_trial_used_at` field, middleware to set plan=pro until expiry

#### B6. **No invoices / billing history** — LOW
**Fix:** New `invoices` table + page `/billing/history`

---

### 🅲️ STRATEGIC FEATURES (ชนะคู่แข่ง)

#### C1. **🎨 AI Style Match (visual)** — 🔥 UNIQUE
Upload รูป → AI แนะนำ template ที่ "เข้ากัน" (color, mood, theme) — ไม่ใช่แค่ filename heuristic
**Current:** filename-based heuristic
**Better:** Send thumbnail to M3 vision API, ask "which template fits this aesthetic?"

#### C2. **🌍 Auto-translate subtitles** — 🔥 UNIQUE
transcribe ไทย → แปลเป็น อังกฤษ/ญี่ปุ่น → burn 2 ภาษา
**Current:** none
**Fix:** Use M3 translate endpoint + bilingual ASS template

#### C3. **📱 Mobile PWA** — 🔥 STRATEGIC
Install as app, offline shell, push notifications
**Current:** web-only
**Fix:** manifest.json + service worker + offline page

#### C4. **🎙 Voice cloning for TTS (VIP)** — 🔥 MONETIZATION
subtitles → TTS voiceover in same video
**Current:** AB Roll has this (VIP only)
**Fix:** Bring TTS to FREE tier as add-on (1 voice/day, Pro unlimited)

#### C5. **🖼 Thumbnail generator** — MEDIUM
Burn แล้ว generate thumbnail (3 frames) → user เลือก cover ใส่ gallery
**Fix:** ffmpeg extract frame + save 3 PNGs

#### C6. **📊 A/B testing for templates** — STRATEGIC
User สร้าง 3 versions ด้วย template ต่างกัน → analytics ว่าอันไหน perform ดี (views, likes)
**Current:** ไม่มี engagement tracking
**Fix:** Add `likes`, `views` columns + small analytics UI

#### C7. **🤝 Collaboration (share for edit)** — STRATEGIC
Send link → another user can edit my cues (no login required? or invite)
**Current:** only view-only gallery
**Fix:** "Share for edit" button → magic link token

#### C8. **🔌 Zapier / Make.com webhook** — STRATEGIC
"When job done → post to Discord / Slack / Notion"
**Fix:** Webhook table + UI in settings

#### C9. **📚 Subtitle language pack** — LOW
Pre-baked translations for common phrases ("Subscribe!", "Like & share")
**Fix:** Static JSON + 1 endpoint to insert into cues

#### C10. **🎯 Real-time AI suggestions while editing cues** — STRATEGIC
แก้คำว่า "ร้านอาหาร" → AI แนะนำ "ร้านอาหาร 🍜" + emoji
**Fix:** Debounced M3 call in EditCuesPage

---

### 🅳️ TECH DEBT (ปรับปรุงคุณภาพ)

| # | Issue | Impact | Effort |
|---|---|---|---|
| D1 | No Sentry/error tracking | Production bugs invisible | 2h |
| D2 | No structured logging | Hard to debug | 3h |
| D3 | No DB migrations (using schema-on-boot) | Risky on prod | 4h |
| D4 | No rate limit per IP (only per user) | Abuse possible | 2h |
| D5 | `static/app.js` is 1 big file (replaced but app.js still 3.4K LoC) | Refactor incomplete | 6h |
| D6 | No OpenAPI spec published (only docs/redoc) | API discoverability | 1h |
| D7 | No CI/CD pipeline | Manual deploy | 8h |
| D8 | No backup strategy for `data/outputs` | Data loss risk | 4h |
| D9 | i18n keys hardcoded in HTML (not in JSON) | Translation pain | 6h |
| D10 | Frontend auth state in localStorage = XSS risk | Security | 3h |
| D11 | No CORS whitelist (currently `*`) | Security | 30m |
| D12 | No graceful shutdown (worker kills mid-job) | UX | 2h |
| D13 | SRT export uses old `get_cues` from removed service | Bug | 1h |

---

## 3. RECOMMENDED ROADMAP

### 🔥 Sprint 1: User Pain (1 week)
1. **A1** Search/filter/sort on jobs list
2. **A2** Browser notifications (Service Worker)
3. **A3** Multi-select + bulk download
4. **A4** Video preview in job detail
5. **A7** Keyboard shortcuts modal
6. **A8** Clone job

### 💰 Sprint 2: Business Model (1 week)
7. **B1** Stripe checkout
8. **B2** Pro feature gates (rate limit, 4K, priority)
9. **B4** Usage analytics chart
10. **B5** 7-day pro trial

### 🎨 Sprint 3: Strategic (1 week)
11. **C1** AI Style Match (vision-based template picker)
12. **C2** Auto-translate subtitles
13. **C3** Mobile PWA
14. **C8** Webhooks (Zapier integration)

### 🛠️ Sprint 4: Tech Debt (parallel, 1 week)
15. **D5** Complete app.js → JS package split
16. **D9** Move i18n to JSON files
17. **D13** Fix SRT export bug
18. **D3** DB migrations (Alembic)
19. **D1** Sentry error tracking

### 📊 Sprint 5: Growth (2 weeks)
20. **C5** Thumbnail generator + gallery cover picker
21. **C6** A/B test templates
22. **C7** Collaboration (share-for-edit)
23. **C10** AI suggestions while editing

---

## 4. QUICK WINS (ทำวันนี้เสร็จ)

| # | Effort | Impact |
|---|---|---|
| A4: video preview in job detail | 30 min | HIGH |
| A8: Clone job button | 1h | HIGH |
| B2: Pro feature flag middleware | 2h | HIGH (unlocks monetization) |
| D11: CORS whitelist | 30 min | HIGH (security) |
| D13: Fix SRT export | 1h | MEDIUM (bug) |
| A1: Search input + status filter | 2h | HIGH |

---

## 5. WHAT WOULD MAKE USER GO "WOW"

1. **Mobile PWA** — ใช้บนมือถือได้ลื่นๆ = competitive advantage (Kapwing ทำไม่ดี)
2. **AI Style Match** — upload รูป → "อันนี้ใช้ Luxury Gold" = unique
3. **Auto-translate** — 1 video → ซับ 3 ภาษา = 3x value
4. **Real-time AI suggestions in editor** — type "ชอบ" → AI offers "❤️ ชอบ" (emoji)
5. **Voice cloning TTS** — ซับ → voice → final video without re-record

---

## 6. SUMMARY

| Category | Count | Priority |
|---|---|---|
| ✅ Existing features | 16 | - |
| 🅰️ User pain points | 8 | 3 critical |
| 🅱️ Business model | 6 | 2 critical |
| 🅲️ Strategic features | 10 | 4 unique |
| 🅳️ Tech debt | 13 | 1 critical (security) |

**Total: 37 improvements identified. 6 quick wins for this week.**

The codebase is solid (refactor done, E2E tests, 2 servers live). The biggest gap is **monetization** (no way to charge). Second biggest is **user retention** (no notifications, no search, no PWA).
