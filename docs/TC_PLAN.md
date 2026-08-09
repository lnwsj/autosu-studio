# AutoSu Studio — Test Plan (5 Layers, 100% Coverage Goal)

> **Why this plan exists**: "Test ผ่าน แต่ prod พัง" — E2E อย่างเดียวจับ dev→prod drift ไม่ได้ทุกอย่าง
> (transformers 5.x, MySQL column, Pydantic vs dict, cache-bust, deploy step)

**Date**: 2026-08-09
**Coverage target**: 100% endpoints + 100% known-bug regression
**App size**: 89 files, 76 endpoints, 11,370 LoC

---

## 🎯 5 Test Layers

| Layer | Type | Speed | Scope | Trigger | Count target |
|---|---|---|---|---|---|
| **L1 Unit** | Pure functions, no I/O | < 0.1s/test | `app/core/`, `app/services/` helpers | Pre-commit | ~80 |
| **L2 API** | httpx + ASGITransport (no real server) | 1-5s/test | All 76 endpoints, all methods | Pre-commit | ~150 |
| **L3 E2E** | Playwright + Chromium | 10-60s/test | User journeys, critical flows | Pre-merge | ~25 |
| **L4 Smoke** | httpx + Playwright (against prod URL) | < 30s total | Health + 5 golden paths | **Post-deploy (MANDATORY)** | ~8 |
| **L5 Regression** | Specific repro of past prod bugs | < 5s/test | 17+ known gotchas | Weekly + per new prod bug | ~20 |

**Total target**: ~280 test cases
**CI time budget**: L1+L2+L3 < 5 min (parallel), L4 < 1 min

---

## 📊 Coverage Map (76 endpoints × 5 layers)

### 1️⃣ Auth & Identity (7 endpoints)
- L2: `POST /register`, `POST /login`, `POST /logout`, `POST /refresh`, `GET /me`, `PATCH /me`, `POST /guest`
- L3: guest auto-flow on first visit, JWT persist across reload, refresh-on-401
- L4: `/api/auth/guest` returns 200, JWT roundtrip
- **Regression**: AUTOGUEST-COLLISION (no double-guest if localStorage valid)

### 2️⃣ Jobs CRUD (8 endpoints)
- L2: `GET /jobs`, `GET /jobs/{id}`, `POST /jobs`, `DELETE /jobs/{id}`, retry-phase (3 modes)
- L3: jobs list with search + filter, job detail with WS, clone button
- L4: create job → list shows it → delete works
- **Regression**: PYDANTIC-VS-DICT (use `getattr`), MYSQL-COL-NAME (`output_zip_path` not `total_zip_path`), NO-JOB-OUTPUTS-TABLE (clear fields not DELETE)

### 3️⃣ Cues & Editor (4 endpoints)
- L2: `GET/POST/PUT/DELETE /jobs/{id}/cues` and `/files`
- L3: editor save → re-burn with new cues
- L4: editor save roundtrip
- **Regression**: textarea `data-field="text"` (input event)

### 4️⃣ Uploads (5 endpoints)
- L2: `POST /jobs/{id}/upload`, `POST /uploads/{id}/chunk`, `POST /uploads/{id}/complete`
- L3: real video upload, progress bar, validation
- L4: tiny video (1MB) upload + probe succeeds

### 5️⃣ ASR + Burn + Normalize (10 endpoints)
- L2: 6 model options (tiny/base/small/medium/pathumma/large) × process endpoints
- L3: full pipeline with Pathumma (5s video → transcript → burn)
- L4: tiny model + 3s video → output video in < 60s
- **Regression**:
  - TRANS-5X (Pathumma generation config — `no_timestamps_token_id=50364`, `task_to_id`, `lang_to_id`)
  - PATH-IMPORT-TOP (not inline)
  - VRAM-PROBE-OOM (probe doesn't kill live worker)

### 6️⃣ Timeline + Karaoke (10 endpoints)
- L2: timeline batch (≤5 clips), karaoke head detection
- L3: batch job creation, multi-clip output
- L4: timeline with 2 clips → 2 outputs
- **Regression**: MAX_CLIPS_PER_JOB = 5 (hardcoded)

### 7️⃣ Templates + Gallery (4 endpoints)
- L2: `GET /templates`, `POST /suggest-templates`, `GET /preview/{id}`, `GET /gallery/jobs/{id}/thumbnail`
- L3: template gallery selection, thumbnail loads
- L4: thumbnail endpoint returns image (200, image/jpeg)
- **Regression**: FFMPEG-MP4-EXT (tmp must keep `.mp4` ext)

### 8️⃣ Dashboard + Stats (3 endpoints)
- L2: `/api/stats`, `/api/dashboard/...`
- L3: dashboard renders counts
- L4: stats endpoint returns JSON

### 9️⃣ WebSocket + SSE (2 endpoints)
- L2: `/ws/jobs/{id}` (auth via query), `/jobs/{id}/events/stream` (SSE)
- L3: live progress badge, 9+ frames in 120s
- L4: WS connect + 1 progress event received
- **Regression**:
  - WS-CLOSE-CODE-403 (4401/4404 → HTTP 403 mapping)
  - WS-NO-UPGRADE-404 (GET without upgrade → 404)
  - WS-AUTH-QUERY-PARAM (browsers can't set headers)

### 🔟 Tokens + Rate Limit (4 endpoints)
- L2: api_tokens CRUD, rate limit 20/day for guest
- L3: token create + use + revoke
- L4: 21st guest request → 429

### 1️⃣1️⃣ Static & Polish (UI only, no API)
- L3: theme switcher (5 themes), sticky editor toolbar, draft auto-save, search/filter, template gallery, clone button, video preview, phase chips, empty states, skeleton
- **Regression**: CACHE-BUST-MISSING (bump `?v=` on every JS)

---

## 🐛 L5 — Regression Suite (17+ Known Bugs)

Every prod bug → dedicated test. **New bug → new test in same PR.**

| # | Bug | Test file | What it verifies |
|---|---|---|---|
| 1 | TRANS-5X | `test_pathumma_transformers_5x.py` | Generate config has `no_timestamps_token_id=50364`, `task_to_id`, `lang_to_id`; `generate(language="thai")` not `"<\|th\|>"` |
| 2 | WS-CLOSE-403 | `test_ws_close_code_403.py` | WS `close(4401)` doesn't map to HTTP 403 to client (test with handshake) |
| 3 | WS-NO-UPGRADE-404 | `test_ws_route_404.py` | GET `/ws/jobs/x` without upgrade → 404 not 500 |
| 4 | ROUTER-ORDER | `test_router_registration_order.py` | Static paths registered BEFORE catch-all (assert via route list) |
| 5 | PYDANTIC-VS-DICT | `test_jobout_pydantic.py` | `JobOut` is BaseModel, code uses `getattr(job, "x", default)` |
| 6 | MYSQL-COL-NAME | `test_mysql_output_zip_path.py` | `jobs.output_zip_path` exists in MySQL schema (not `total_zip_path`) |
| 7 | NO-JOB-OUTPUTS-TBL | `test_no_job_outputs_table.py` | Retry-phase doesn't try `DELETE FROM job_outputs` (uses UPDATE clear) |
| 8 | PATH-IMPORT-TOP | `test_path_import_at_top.py` | All .py files import Path at top (no inline `from pathlib import Path`) |
| 9 | AUTOGUEST-COLLISION | `test_autoguest_no_collision.py` | Page with valid localStorage session does NOT call `/api/auth/guest` |
| 10 | CACHE-BUST | `test_cache_bust_bumped.py` | `app.js?v=` and `15-polish.css?v=` versions match latest commit date |
| 11 | BACKEND-NOT-RESTARTED | (smoke test only) | Post-deploy smoke must pass = proxy for "service restarted" |
| 12 | PYCACHE-STALE | `test_no_stale_pycache.py` | Post-deploy script: `find app -name __pycache__ -exec rm -rf {} +` ran |
| 13 | SFTP-PERMS | (deploy script only) | Post-upload `chown -R sj88:sj88` ran |
| 14 | FFMPEG-MP4-EXT | `test_ffmpeg_tmp_mp4_ext.py` | All `ffmpeg ... tmp.*.tmp` patterns use `.tmp.mp4` not bare `.tmp` |
| 15 | CHROMIUM-PATH | `test_chromium_path_exists.py` | `/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome` exists |
| 16 | WAIT-DOMCONTENTLOADED | `test_e2e_uses_domcontentloaded.py` | All E2E tests use `wait_until="domcontentloaded"` not `networkidle` |
| 17 | AI-NAME-SCRUB | `test_no_ai_brand_names.py` | `grep -E 'genaipro\|minimax\|whisper-large-v3\|Pathumma\|M3' static/ app/` returns no public-facing matches (UI shows "AI") |
| 18 | VRAM-PROBE-OOM | `test_vram_probe_safe.py` | VRAM probe script stops service first |
| 19 | FFMPEG-GUARD | `test_ffmpeg_guard_active.py` | `ffmpeg_guard.py` enforces timeout + memory limit |
| 20 | DEPLOY-MISSING-FILES | `test_deploy_bundle_complete.py` | `source.zip` includes all HTML+CSS+JS+app/, not just code |

---

## 🔥 L4 — Post-Deploy Smoke (MANDATORY before declaring done)

**Script**: `tests/smoke/post_deploy.sh` + `tests/smoke/post_deploy.py`

```bash
# 1. Health
curl -fsSL https://freesub.cutdee.com/api/healthz → 200 + {"ok":true}

# 2. Golden: create guest
curl -X POST /api/auth/guest → {user, access_token, refresh_token}

# 3. Golden: list jobs
curl -H "Authorization: Bearer $TOK" /api/jobs → 200 + []

# 4. Golden: list templates
curl /api/templates → 200 + [{...21 templates}]

# 5. Browser: home loads, gallery loads, jobs loads
playwright: page.goto(/) → hero visible
playwright: page.goto(/#/gallery) → grid visible
playwright: page.goto(/#/jobs) → list visible (empty or items)

# 6. WebSocket: connect + receive 1 event
ws://.../ws/jobs/$RANDOM_JOB?token=$TOK → 1 frame within 5s

# 7. Static assets: app.js + 15-polish.css have cache-bust
curl app.js?v=... → 200, version matches latest
curl 15-polish.css?v=... → 200, version matches latest

# 8. AI brand name scrub: no genaipro/minimax/Pathumma in HTML
curl / | grep -E 'genaipro|minimax|Pathumma' → 0 matches
```

**Pass criteria**: ALL 8 checks pass in < 30s
**Failure**: auto-rollback (if blue/green) or page on-call

---

## 📁 File Structure

```
tests/
├── conftest.py                 # NEW: shared fixtures
├── pytest.ini                  # NEW: config
├── helpers/                    # NEW: shared utilities
│   ├── __init__.py
│   ├── auth.py                 # guest(), register(), refresh_token()
│   ├── video.py                # make_tiny_video(), upload_to_job()
│   ├── jobs.py                 # create_job(), wait_for_status(), clone_job()
│   ├── db.py                   # mysql_query(), sqlite_query()
│   ├── ws.py                   # ws_connect(), ws_recv()
│   └── browser.py              # login_as_guest(), set_localstorage()
├── unit/                       # L1 — pure functions
│   ├── conftest.py
│   ├── test_scrub_model_names.py
│   ├── test_format_mem.py
│   ├── test_pathumma_config.py     # REG-1
│   ├── test_ai_brand_scrub.py      # REG-17
│   └── ...
├── api/                        # L2 — per router
│   ├── conftest.py             # client fixture (ASGITransport)
│   ├── test_auth.py
│   ├── test_jobs.py
│   ├── test_uploads.py
│   ├── test_cues.py
│   ├── test_asr_burn.py
│   ├── test_timeline.py
│   ├── test_gallery.py
│   ├── test_dashboard.py
│   ├── test_tokens.py
│   ├── test_ratelimit.py
│   ├── test_ws_handshake.py        # REG-2, REG-3
│   └── ...
├── e2e/                        # L3 — browser flows (existing, expand)
│   ├── conftest.py             # (existing)
│   ├── test_*.py               # 6 files
│   └── ...
├── smoke/                      # L4 — post-deploy
│   ├── post_deploy.sh
│   ├── post_deploy.py
│   └── test_smoke_health.py
├── regression/                 # L5 — known bugs
│   ├── conftest.py
│   ├── test_pathumma_transformers_5x.py
│   ├── test_pydantic_jobout.py        # REG-5
│   ├── test_mysql_output_zip_path.py  # REG-6
│   ├── test_router_order.py           # REG-4
│   ├── test_autoguest_collision.py    # REG-9
│   ├── test_chromium_path.py          # REG-15
│   └── ...
└── README.md
```

---

## ⚙️ Tooling

### conftest.py (root)
```python
# Shared fixtures:
@pytest.fixture
def client():           # httpx + ASGITransport (no real server, fast)
@pytest.fixture
def auth_token():       # guest JWT
@pytest.fixture
def tiny_video():       # 1MB 5s MP4 (ffmpeg-generated)
@pytest.fixture
def job_factory():      # create_job(...) with cleanup
@pytest.fixture
def db_engine():        # MySQL (prod) or SQLite (test)
@pytest.fixture
def ws_url():           # ws://... with auth
```

### pytest.ini
```ini
[pytest]
testpaths = tests
markers =
    unit: L1 pure function tests (no I/O)
    api: L2 API integration (httpx)
    e2e: L3 browser flow (Playwright)
    smoke: L4 post-deploy (against prod URL)
    regression: L5 known-bug repro
    slow: > 5s per test
addopts = -ra -q --tb=short
```

### CI Gate (PR merge blocking)
- ✅ L1 + L2 must pass 100%
- ✅ L3 must pass 95% (allow flaky network)
- ✅ L4 must pass before merge to main
- ✅ L5 must pass (any new prod bug → new test in same PR)

---

## 📅 Cadence

| Trigger | Run | Time budget |
|---|---|---|
| Pre-commit | L1 | < 30s |
| Pre-merge (PR) | L1 + L2 + L3 | < 5 min |
| **Post-deploy (MANDATORY)** | L4 | < 1 min |
| Weekly | L1 + L2 + L3 + L5 | < 10 min |
| On prod incident | Add new L5 case | < 5 min |

---

## 🚀 Rollout Plan (4 weeks)

### Week 1 — Foundation
- [ ] Create `helpers/` (auth, video, jobs, db, ws, browser)
- [ ] Create root `conftest.py` + `pytest.ini`
- [ ] Create L2 smoke: `test_health.py`, `test_auth.py` (5 endpoints)
- [ ] Create L4 smoke script: `post_deploy.sh`
- [ ] Wire smoke into deploy workflow
- **Stop ship feature work, fix coverage gap first**

### Week 2 — L2 API coverage
- [ ] L2 tests for all 11 routers (~150 tests)
- [ ] L5 regression for top 5 prod bugs (TRANS-5X, PYDANTIC, MYSQL-COL, ROUTER-ORDER, AUTOGUEST)
- [ ] First CI run: ~250 tests, 5 min

### Week 3 — L1 unit + L3 expand
- [ ] L1 unit tests for core/ helpers
- [ ] L3 E2E: AB Roll (VIP), per-phase retry, normalize, drafts
- [ ] L5 regression: all 17 known bugs

### Week 4 — Polish + enforcement
- [ ] Coverage report (pytest-cov)
- [ ] Pre-merge CI gate
- [ ] Post-deploy smoke auto-run
- [ ] Weekly L5 cron

---

## 🎯 Success Criteria

- **L4 smoke runs in < 30s** post-deploy
- **L2 API tests run in < 2 min**
- **All 17 known bugs have regression test** (zero re-occurrence)
- **"Test ผ่าน แต่ prod พัง" incidents → 0** (catch in L2/L4)
- **CI blocks merge** if any L1/L2 fails
- **Post-deploy blocks announcement** if L4 fails

---

## 🔗 References

- 17 known gotchas: see `agent_memory` HOT rules + topics
- Existing E2E: `tests/e2e/` (6 files)
- App: 89 files, 76 endpoints, 11,370 LoC
- CodeHub v0.5.6 = latest shipped
