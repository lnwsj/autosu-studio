# AutoSu Studio — Master Plan v1.0

> **Created:** 2026-08-04 · **Updated:** 2026-08-09 · **Status:** Active
> **Scope:** UI/UX + Backend architecture overhaul to make AutoSu Studio
> production-grade, faster, smarter, and more delightful than the current v0.4.

### Update 2026-08-09 — v1.5.0 Performance Optimization (4.73x)

End-to-end job time on the 23.6 s Thai workshop clip dropped from **48 s
to 10.16 s** on the dev box.  Profile → optimize → measure cycle
captured the ASR as the dominant cost (37 s of the original 48 s)
and the burn as a secondary cost.

| Tier | Change | Result |
|---|---|---|
| 1 | Default model `medium`, NVENC `p1` + tune, model prewarm | 48s → 25.4s (1.89x) |
| 2 | Adaptive `large`→`medium` cap, pre-extract audio once | 25.4s → 24.92s (1.93x cumulative) |
| 3 | Auto-select Pathumma (`biodatlab/whisper-th-medium-combined`) for Thai, CUDNN cleanup fallback | 24.92s → 10.46s (4.59x cumulative) |
| 3+ | Greedy decode, capped `max_new_tokens`, opt-out pre-burn VRAM free on 4 GB | 10.46s → **10.16s (4.73x cumulative)** |

Full benchmark with `scripts/tier3_bench.py`.  Per-stage breakdown in
`CHANGELOG.md` (v1.5.0).  Next tier (architectural) would target <6 s
on this clip via a GPU worker pool + streaming ASR.

### Update 2026-08-07 — Dev box `sj88ai` online
New multi-instance dev box (`sj88ai` / 192.168.1.42) runs prod (port 55501) + dev (port 44441)
side-by-side on Ubuntu 26.04 / Python 3.14 / NVIDIA RTX 2050 (driver 580). See `SERVER.md`
for full inventory and `RUNBOOK.md` for the dual-instance daily-check flow.

---

## 1. Current State Audit (2026-08-04)

### What works
- ✅ 6 routes: Dashboard, New Job, My Jobs, History, Normalize, Settings, Developer
- ✅ Guest mode (auto-create anon user, no signup)
- ✅ JWT + cookie + API tokens (`asu_xxx`) auth
- ✅ Multi-tenant MySQL backend (<mysql-host>:3306)
- ✅ 21 subtitle templates + ffmpeg burn pipeline
- ✅ Whisper small/medium/large + M3 spellfix
- ✅ Cue editor (GET/PUT) + SRT/VTT export + Re-burn
- ✅ Per-job memory cleanup (ffmpeg kill + whisper unload + RAM/VRAM log)
- ✅ 4 commits pushed to GitHub `lnwsj/autosu-studio`
- ✅ Multi-user isolation (cross-user → 404)

### What's missing (the gap to v1.0)

| # | Pain Point | Impact | Frequency |
|---|---|---|---|
| 1 | No real-time progress (pct only, no ETA) | High | Every job |
| 2 | No way to preview a template before running | High | Every job |
| 3 | No multi-file batch upload | High | Power users |
| 4 | No drag-and-drop file upload | Medium | First impression |
| 5 | No keyboard shortcuts | Medium | Power users |
| 6 | Cancel button is just a label, not a feature | High | Failed jobs |
| 7 | No way to retry only the failed step (transcribe vs burn) | High | Errors |
| 8 | No "compare before/after" preview | High | Quality control |
| 9 | Cues editor has no waveform / no seek-to-cue | Medium | Editing |
| 10 | No internationalization (English UI only) | Low | Non-Thai users |
| 11 | No PWA / installable | Medium | Mobile |
| 12 | No share link for done jobs | Medium | Sharing |
| 13 | No email notification when job done | Medium | Long jobs |
| 14 | No webhook (for power-user integration) | Low | Devs |
| 15 | No API rate limit per user | Medium | Abuse protection |
| 16 | No retry on transient ffmpeg failures | High | Reliability |
| 17 | No clip preview for Normalize | High | Quality control |
| 18 | No "smart preflight" before queue (warn if whisper can't fit) | High | Errors |
| 19 | Templates are a dropdown, no visual comparison | Medium | Discovery |
| 20 | No autosave of upload + settings | Low | Convenience |
| 21 | Single language (English) — no Thai UI | Medium | Thai users |
| 22 | No bulk operations on History (already have bulk delete) | - | - |
| 23 | No per-template preview video (5s sample) | High | Discovery |
| 24 | No "I'm feeling lucky" AI auto template picker | Medium | New users |
| 25 | Subtitle Wizard (multi-step flow) is missing | High | First-time UX |

---

## 2. UI/UX Improvement Plan

### 2.1 Tier-1 (must-have, ≤2 weeks)

#### 2.1.1 **Real-time progress with WebSocket**
- Replace polling with WebSocket `/ws/jobs/{id}`
- Events: `transcribe.progress (0-100)`, `spellfix.start`, `burn.progress (0-100)`, `done`
- Show: progress bar + ETA + current stage + ffmpeg speed
- Backend: `app/routers/ws.py` + asyncio task
- **Effort:** 2-3 days

#### 2.1.2 **Template Preview — visual sample**
- Each of 21 templates gets a 5-second sample video (pre-rendered)
- Click "Preview" → modal plays sample
- Save user clicks per template (so we can show "Most used")
- **Effort:** 1 day (record 5s × 21 templates = 105s, can automate with ffmpeg + multiple ASS files)

#### 2.1.3 **Subtitle Wizard (multi-step)**
Step-by-step flow for first-time users:
1. **Upload** — drag-and-drop + click
2. **Pick template** — visual grid (thumbnails)
3. **Configure** — language, model, font, position
4. **Review transcript** — see cues as they get generated (live)
5. **Edit cues** (optional) — skip or refine
6. **Burn** — show progress
7. **Download** — MP4 + SRT + VTT bundle

Existing "New Job" page becomes a "Quick mode" (1-step for power users).
**Effort:** 1 week

#### 2.1.4 **Cancel + Retry buttons that work**
- Cancel: SIGKILL ffmpeg + whisper via cancel_check (already done) + mark status=cancelled
- Retry: re-run only the failed phase (transcribe / burn) instead of re-doing everything
- Re-burn: already exists
- **Effort:** 1-2 days

#### 2.1.5 **Compare before/after**
- On job detail, side-by-side video player
- Original (left) vs Burned (right)
- Sync playhead, sync zoom
- **Effort:** 1-2 days

#### 2.1.6 **Drag-and-drop upload**
- Drop zone on New Job + Normalize
- Visual feedback (border highlight, file count)
- **Effort:** 0.5 day

### 2.2 Tier-2 (nice-to-have, ≤1 month)

#### 2.2.1 **PWA (installable + offline shell)**
- `manifest.json` + service worker
- Install banner on mobile/desktop
- Offline: dashboard cache + 404 fallbacks
- **Effort:** 3 days

#### 2.2.2 **i18n (English + Thai)**
- Extract all UI strings to `i18n/en.json` + `i18n/th.json`
- `data-i18n` attributes in HTML
- Language toggle in header
- **Effort:** 3-4 days

#### 2.2.3 **Keyboard shortcuts**
- `?` → help modal
- `n` → new job
- `j` → my jobs
- `h` → history
- `space` → play/pause (job detail)
- `←/→` → skip 5s
- `e` → edit cues
- `d` → download
- **Effort:** 1 day

#### 2.2.4 **Smart preflight**
- Before queueing, check:
  - VRAM available vs whisper model size
  - Free disk space
  - Audio stream present (else warn "no audio")
  - File size < limit
- Show warnings before user commits
- **Effort:** 2 days

#### 2.2.5 **Webhooks (job.done, job.error)**
- User can register webhook URL in Developer
- Backend posts JSON on status change
- Signed with HMAC for security
- **Effort:** 3 days

#### 2.2.6 **Email notifications**
- Port from subcut's `app/core/email.py`
- Per-user toggle in Settings
- SMTP_HOST/PORT/USER/PASS env config
- **Effort:** 2 days

#### 2.2.7 **API rate limit per user**
- 100 jobs/hour, 1000 req/hour per user
- Redis-free: in-memory token bucket
- 429 Too Many Requests with Retry-After header
- **Effort:** 2 days

#### 2.2.8 **Subtitle export to more formats**
- TTML (broadcast standard)
- STL (EBU)
- ASS (already have)
- WebVTT (already have)
- SRT (already have)
- **Effort:** 1-2 days

#### 2.2.9 **Cue editor improvements**
- Waveform display (audio peaks)
- Click waveform to seek video
- Click cue to seek video to that time
- Inline timing adjustment (drag cue edges)
- **Effort:** 1 week

#### 2.2.10 **AI auto template picker**
- Use M3 to analyze video first frame
- Recommend template based on content type:
  - Talking head → `outline` (readable)
  - Tutorial → `box` (boxed)
  - Vlog → `yellow_pop` (social)
  - News → `blue_glow` (formal)
- **Effort:** 3 days

### 2.3 Tier-3 (polish, future)

- **Custom template builder** — user uploads font + picks color → save as private template
- **Voice clone** — TTS integration (deprecated per user)
- **Auto-thumbnail picker** — AI picks best frame for video poster
- **Multi-track subtitle** — primary + secondary language overlay
- **Speaker diarization** — distinguish speakers in transcript
- **Background music detection** — auto-lower music during speech
- **AI highlight reel** — auto-pick best 60s from long video
- **VEO integration** — AI video generation (deprecated per user)
- **Live streaming** — RTMP → AutoSu → Twitch/YouTube
- **Mobile app** — React Native shell around the web

---

## 3. Backend Architecture Plan

### 3.1 Performance

#### 3.1.1 **Async I/O**
- Switch FastAPI sync handlers to async where possible
- Use `httpx` instead of `requests` for M3 API
- Use `aiofiles` for file I/O
- **Effort:** 1 week
- **Impact:** 2-3× throughput on uploads

#### 3.1.2 **Streaming uploads**
- Skip 8MB chunk buffer — stream directly to disk
- `UploadFile` with `read(chunk_size)` in loop
- **Effort:** 1 day
- **Impact:** 50% less RAM per upload

#### 3.1.3 **Job queue v2**
- Replace single-thread worker with `asyncio.Queue` + semaphore
- `APP_WORKER_MAX_CONCURRENCY=1` already (good)
- Add priority queue (admin > pro > free)
- **Effort:** 3 days

#### 3.1.4 **Whisper model warming**
- Pre-load `small` model on startup
- Pre-load `medium` after 5min idle
- **Effort:** 0.5 day
- **Impact:** First job 8s faster

#### 3.1.5 **GPU affinity**
- Pin worker to specific GPU
- Multiple workers on multi-GPU
- **Effort:** 2 days

### 3.2 Reliability

#### 3.2.1 **Retry on transient failures**
- ffmpeg exit code 137 (OOM kill) → retry with smaller CRF
- Network blip on M3 → retry with exponential backoff
- DB connection drop → reconnect with pool
- **Effort:** 2 days

#### 3.2.2 **Health probes**
- `/healthz` (current) — liveness
- `/readyz` — readiness (DB + ffmpeg + whisper model loaded)
- `/metrics` — Prometheus format
- **Effort:** 1 day

#### 3.2.3 **Structured logging**
- JSON logs to stdout (for log aggregation)
- Request ID tracking
- Slow query log (>500ms)
- **Effort:** 2 days

#### 3.2.4 **Backup + restore**
- Daily MySQL dump to `/opt/autosu-studio/backups/`
- S3 sync (optional)
- One-click restore from web UI
- **Effort:** 2 days

#### 3.2.5 **Disk space guard**
- Reject upload if free < 1GB
- Auto-cleanup of old outputs (>30 days)
- **Effort:** 1 day

### 3.3 Security

#### 3.3.1 **API rate limit**
- Token bucket per user/IP
- Configurable per-endpoint
- **Effort:** 2 days (see 2.2.7)

#### 3.3.2 **CORS hardening**
- Whitelist allowed origins
- No `*` for credentials
- **Effort:** 0.5 day

#### 3.3.3 **Input validation**
- Max file size (500MB default)
- Allowed MIME types (video/mp4, video/quicktime, etc.)
- Filename sanitization
- **Effort:** 1 day

#### 3.3.4 **Audit log**
- All state-changing API calls logged
- Includes: user, action, target, IP, user-agent, result
- Stored in DB with 90-day retention
- **Effort:** 3 days

#### 3.3.5 **CSRF protection**
- Double-submit cookie pattern
- For state-changing endpoints
- **Effort:** 1 day

#### 3.3.6 **2FA (TOTP)**
- Optional per-user
- QR code setup
- Backup codes
- **Effort:** 3 days

### 3.4 Observability

#### 3.4.1 **Prometheus metrics**
- `autosu_jobs_total{status,mode}`
- `autosu_job_duration_seconds{mode,status}`
- `autosu_whisper_load_seconds{model}`
- `autosu_ffmpeg_active`
- `autosu_gpu_memory_used_mb`
- `autosu_http_requests_total{endpoint,status}`
- **Effort:** 3 days

#### 3.4.2 **Grafana dashboard**
- Pre-built JSON
- Per-job drill-down
- Anomaly detection
- **Effort:** 2 days (after metrics)

#### 3.4.3 **Sentry / error tracking**
- `sentry-sdk[fastapi]`
- Capture exceptions + breadcrumbs
- **Effort:** 0.5 day

#### 3.4.4 **Job trace timeline**
- Per-job visual timeline of: upload → transcribe → spellfix → burn → done
- All events with timestamps + duration
- Stored in `job_events` table (already exists)
- **Effort:** 1 day (UI: 2 days)

### 3.5 Scale

#### 3.5.1 **Multi-worker**
- Multiple uvicorn workers (`--workers 2`)
- Or: separate worker process (already have `JobWorker`)
- **Effort:** 2 days

#### 3.5.2 **Redis cache**
- Cache user profile, templates
- Replace in-process token bucket
- Pub/sub for WebSocket fanout
- **Effort:** 1 week

#### 3.5.3 **S3 / MinIO for outputs**
- Stream large files to S3
- CDN delivery for downloads
- Lifecycle policy: archive >30d
- **Effort:** 1 week

#### 3.5.4 **Kubernetes manifests**
- Deployment + HPA
- ConfigMap + Secret
- Ingress + cert-manager
- **Effort:** 3 days

---

## 4. Prioritization Matrix

| Tier | Time | Items | Impact |
|---|---|---|---|
| **Tier 1** | 2 weeks | Real-time progress, Template preview, Subtitle Wizard, Cancel/Retry, Compare before/after, Drag-drop | 🚀🚀🚀 |
| **Tier 2** | 1 month | PWA, i18n, Keyboard, Smart preflight, Webhooks, Email, Rate limit, More export formats, Cue editor v2, AI template picker | 🚀🚀 |
| **Tier 3** | 2 months | Custom templates, Speaker diarization, Music detection, Highlight reel, Live streaming | 🚀 |

---

## 5. Recommended Sprint Plan

### Sprint 1 (this week) ✅ DONE (commit 87de95f + fix 05e3dca)
1. ✅ Real-time progress (WebSocket) — incl. nginx WS proxy fix
2. ✅ Drag-and-drop multi-file upload (queue with per-file progress)
3. ✅ Cancel + Retry buttons that work

**WebSocket nginx gotcha (saved in memory!):**
A separate `location ~ ^/(api/)?ws/` block matched the WS URL but
*stripped the upgrade*. uvicorn was logging the request as
`"GET /ws/jobs/{id}"` instead of `"WebSocket /ws/jobs/{id}"` and
returning 404. The fix is to put `proxy_set_header Upgrade $http_upgrade`
+ `proxy_set_header Connection $connection_upgrade` (where
`$connection_upgrade` comes from a `map` directive) inside the catch-all
`location /`. See `deploy/nginx/<prod-domain>.ssl.conf` for
reference.

### Sprint 2 (next week) ✅ DONE (commits b8242a0, df374f3, f41ba32)
4. ✅ Template preview (5s sample videos × 21) — `/api/subtitle/preview/{id}` with disk cache
5. ✅ Compare before/after (job detail) — split-screen player with sync playback
6. ✅ Smart preflight (warn before queue) — `/api/preflight` + `/api/preflight/warn`

### Sprint 3 (current) ✅ DONE (commits 828b58d, 698a77a)
7. ✅ Subtitle Wizard (7-step flow) — wizard-stepper + 7 panels
8. ✅ AI template picker — `/api/autosu/suggest-templates` (M3-powered)
9. Keyboard shortcuts — DEFERRED to Sprint 4 (nice-to-have, not blocking)

**Template preview UX:** Each of the 21 template cards now has a small
"▶ Preview" button. Click → modal with autoplay video showing a 5s
test-pattern demo with the chosen template applied. First call ~1s,
cached calls <100ms. The user's current font color is honored.

**Compare before/after UX:** New "Compare Before / After" panel on the
job detail page. Side-by-side or stacked layout, "Play Both" button
syncs playback, scrubbing on one updates the other. 3 layout options.

**Smart preflight UX:** When user picks a file, model, or toggles
spellfix, a preflight panel shows ETA + VRAM status + warnings. Hard
errors (e.g. large model + only 3.9GB VRAM free) block the submit
button. Soft warnings show in yellow. "All clear" is a green check.

**Subtitle Wizard UX:** New Job page restructured into 7-step wizard:
Upload → AI Analysis → Style → Text → Model → Preflight → Submit.
Top stepper shows progress (green = done, indigo = current, dim = future).
Click any completed step to jump back. Step 5 uses visual model cards
with VRAM/speed meta. Step 7 shows a clean summary card.

**AI Template Picker UX:** When user adds a file, M3 (or heuristic fallback)
suggests 3 templates with 8-15 word reasoning. Purple gradient panel
above template picker. One click to apply. Source badge: '✨ AI-powered
(M3)' or '🧠 Smart fallback'. 4.3s response time from M3.

### Sprint 3
7. Subtitle Wizard (7-step flow) — ✅ done (commit 698a77a)
8. Keyboard shortcuts — DEFERRED
9. AI template picker (basic) — ✅ done (commit 828b58d)

### Sprint 4 — Pathumma Thai ASR
10. ✅ Pathumma Whisper large-v3 integration (1.54B params, 2.3GB VRAM)
11. ✅ Benchmark vs Typhoon: Pathumma wins on broken chars (0 vs 12-21), CER slightly better (62.3% vs 62.7%)
12. ✅ Frontend model card with 🇹🇭 purple gradient
13. ✅ M3 spellfix integration
14. ✅ i18n TH+EN for Pathumma model
15. ✅ Critical bug fix: `_extract_cues_pathumma` returned `(cues, detected_language)` instead of `(cues, "")` — caused `err="th"` and immediate burn skip
16. ✅ pythainlp `word_tokenize("newmm")` for Thai tokenization (dict corpus not bundled)
17. ✅ Pathumma cue grouping — group `max_words_per_line` chunks per cue with min 0.5s display (was 108 cues × 0.25s = unreadable; now 24 cues × 1.16s with default 4)

### Sprint 5
14. PWA + i18n skeleton
15. Email notifications
16. Webhooks
17. More export formats (TTML, STL)

### Sprint 5
14. Cue editor v2 (waveform, seek)
15. Rate limit
16. Prometheus metrics
17. Audit log

### Sprint 6
18. Custom template builder
19. Speaker diarization
20. Admin moderation

---

## 6. Open Questions

1. **Mobile app or PWA?** — User said "make it not require login" → suggests web-first. PWA is faster.
2. **Multi-language priority?** — Thai first (user's audience), then English. Or English first then Thai?
3. **Webhooks or email first?** — Webhooks cheaper, but email more universal.
4. **TTS removed per user** — confirm we don't bring it back.
5. **VEO removed per user** — confirm same.
6. **GreenScreen / AB Roll / AI AutoCut** — port from tt2026? Adds ~3 weeks each.
7. **License model** — keep free, or add Pro tier ($5/mo for priority queue + more whisper models)?

---

## 7. Success Metrics (90 days from v1.0 release)

| Metric | Target | Current |
|---|---|---|
| Daily active users | 50 | ~5 |
| Avg job completion | 60s | 76s |
| First-job-success rate | 95% | ~60% (sine audio) |
| p95 API latency | <200ms | ~500ms |
| Daily jobs processed | 200 | ~30 |
| User satisfaction (NPS) | +30 | TBD |

---

## 8. What NOT to Build (deferred)

- ❌ VEO integration (deprecated per user)
- ❌ TTS generator (deprecated per user)
- ❌ Class SSO integration (deprecated per user)
- ❌ Multi-tenant org structure (overkill for current scale)
- ❌ AI prompt marketplace (off-topic)
- ❌ White-label / multi-tenant (off-topic)
- ❌ Blockchain anything (lol)

---

### Sprint 4.5 — User Manual
17. ✅ Thai-language user manual (20 sections, 18 screenshots, single-file HTML)
18. ✅ Deployed to https://<prod-domain>/manual/ (HTTPS, 7-day cache)
19. ✅ Public mirror: https://ido5z5vrug8nc.space.minimax.io
20. ✅ Nginx config: added /manual static location + SSL server block (managed by Certbot)

*End of plan. Ready for execution.*
