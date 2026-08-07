# 📜 AutoSu Studio — Changelog

> **Audience:** End users, integrators, anyone tracking what's changed.
> **Format:** [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — versioned, dated, categorized.
> **Last updated:** 2026-08-06

---

## 📋 Table of Contents

- [Unreleased](#unreleased)
- [v2.0.0 - 2026-08-05 — AiSub secure web rebuild](#v200---2026-08-05--aisub-secure-web-rebuild)
- [v1.4.2 - 2026-08-05 — Pathumma Production](#v142---2026-08-05--pathumma-production)
- [v1.4.1 - 2026-08-05 — Pathumma Integration](#v141---2026-08-05--pathumma-integration)
- [v1.4.0 - 2026-08-04 — Public Gallery + i18n](#v140---2026-08-04--public-gallery--i18n)
- [v1.3.0 - 2026-08-04 — Sprint 2 Features](#v130---2026-08-04--sprint-2-features)
- [v1.2.0 - 2026-08-04 — Sprint 1 (WebSocket) and 0](#v120---2026-08-04--sprint-1-websocket-and-0)
- [v1.1.0 - 2026-08-04 — Sprint 0 (Foundation)](#v110---2026-08-04--sprint-0-foundation)
- [v1.0.0 - 2026-08-04 — Initial Release](#v100---2026-08-04--initial-release)

---

## [Unreleased]

### Fixed (engine + frontend)

- `_ffprobe_video_size` no longer defaults to 1080x1920 (vertical) on error — now 1280x720 (16:9) so landscape videos render correctly
- `autosu_engine.run_autosu_on_outputs` sidecar lookup now uses proper path manipulation instead of `str.replace(".mp4", ext)` which would corrupt paths containing `.mp4` elsewhere
- `JobDetail.loadTemplates` now actually fetches and populates the re-burn dropdown (was a no-op stub)
- `_rate_events` rate-limiter now garbage-collects idle client buckets every 5 min (TTL 10 min) — was unbounded growth
- `autosu_settings._WINDOWS_FONT_CANDIDATES` no longer references a personal Google Drive path

### Security

- Registered `admin@aisub.cutdee.com` with the Let's Encrypt account so cert-expiry notifications will deliver
- Added `app/__init__.py:2` version is now `2.0.0` (was `0.1.0` — visible in `/api/config` already but not in `__version__`)

### Documentation

- Added `docs/adr/013-aisub-isolated-rebuild.md` — formal record of the v2.0.0 architectural decision
- Added the evidence-first production acceptance record for release `aisub_20260806_010302`
- Recorded failed/invalidated attempts, SSL details, paired UI/API results and independent media audit

---

## [v2.0.0] - 2026-08-05 — AiSub secure web rebuild

### Added

- Responsive dark/yellow Create and Normalize workflow for `aisub.cutdee.com`
- Manifest-backed, owner-scoped chunk upload with exact size and SHA-256 checks
- Explicit job submit, authenticated normalize preview, input/output media endpoints
- Production fail-fast security config, request IDs, rate limits, security headers and readiness
- Isolated nginx/systemd/SQLite deployment topology and paired-evidence documentation

### Fixed

- Rotated refresh response, verified password change and SQLite placeholder/PAT defects
- Cancel/delete/rerun/compare/normalize frontend/API contract mismatches
- Absolute path leakage, auto-job creation and process-wide FFmpeg killing
- Settings persistence with slots dataclass and worker JSON scoping

### Security

- Guest, gallery, webhooks, query-token realtime and fake re-burn are fail-closed in production
- Production refuses weak auth secret, wildcard CORS or wildcard trusted hosts
- Existing v1.x claims are historical records, not evidence that v2 production acceptance passed

### Verified deployment

- Deployed isolated release `aisub_20260806_010302` to `https://aisub.cutdee.com`
- Let's Encrypt certificate SAN verified; HTTP redirects to HTTPS and Certbot timer is active
- Final paired Production run passed `85/85` with 20 screenshots and 47 matched API triplets
- Independent remote media audit passed `40/40`; downloaded hashes matched 6/6
- Acceptance scope is model `small` with the English fixture; untested models/languages are not implied

---

## [v1.4.2] - 2026-08-05 — Pathumma Production

> **Pathumma fully production-ready** with all known bugs fixed, comprehensive docs.

### Added
- **User manual** at `https://freesub.cutdee.com/manual/` (20 sections, 18 screenshots)
- **Project proposal** at `https://freesub.cutdee.com/proposal/` (22 sections, 16 screenshots)
- **Full handoff package** with server credentials, systemd units, nginx configs, cron scripts
- **Nginx SSL config** for `freesub.cutdee.com` (was HTTP-only before)

### Fixed
- **Cue grouping** for Pathumma — was producing 1-3 char tokens at 0.25s/cue, now groups by `max_words_per_line` (default 4 = 1.16s/cue)
- **5 endpoint doc bugs** in manual:
  - `/api/healthz` → `/healthz`
  - `POST /api/jobs/{id}/cancel` → `DELETE /api/jobs/{id}`
  - `POST /api/preflight` → `POST /api/preflight/warn`
  - `/api/ws` → `/ws/jobs/{id}`
  - `model_loaded` clarification (config field, not actual VRAM)

### Performance
- E2E test: 27s video → 24 cues, ~1.16s each, 40s total processing
- Output: 42 MB MP4, 1.7 KB SRT, 3.2 KB ASS
- VRAM: 2.3 GB (Pathumma) + 0.3 GB (ffmpeg) + 1.9 GB (other) = 4.5 GB / 6 GB

### Documentation
- `README.md` (22.8 KB) — handoff with credentials
- `SECURITY.md` (5.9 KB) — secrets handling
- `PLAN.md` (17.5 KB) — roadmap
- `deploy/manual/` (31 files, 4.7 MB) — user manual
- `deploy/proposal/` — business proposal

### Security
- Credentials in README (user authorized for private repo, with SECURITY.md warning)
- All `.env` files gitignored
- `chmod 600` on production .env

---

## [v1.4.1] - 2026-08-05 — Pathumma Integration

> **Pathumma Thai ASR** integrated as primary model for Thai content.

### Added
- **Pathumma support** (`nectec/Pathumma-asr-large-v3`):
  - HF transformers-based, not openai-whisper
  - 2.3 GB VRAM (vs 10 GB Whisper large)
  - Thai-specialized: 62.3% CER vs 62.7% Typhoon
  - 0 broken chars (Typhoon has 12-21 bug)
  - 1.5s load time (vs 2.7s Typhoon)
- **Cue grouping** with `max_words_per_line` (1-5, default 4)
- **i18n helper text** for `max_words_per_line` setting (TH/EN)
- **Pathumma model whitelist** in `ASR_MODELS_SET`

### Changed
- Default model for Thai: `large-v3` → `pathumma` (when language=th)
- `_extract_cues_pathumma` returns `(cues, "")` — empty error = success

### Fixed
- **CRITICAL bug**: `_extract_cues_pathumma` returned `(cues, "th")` causing "err=th" and immediate burn skip
- **CUDA 12 compatibility**: ctranslate2 4.8 + nvidia-cublas-cu12 install
- **Tokenizer fallback**: faster-whisper uses openai/whisper-tiny when HF model lacks `tokenizer.json`

### Performance
- Pathumma RTF: 0.27x (27s video → 7s ASR)
- Total: ASR 7s + burn 25s + I/O 8s = ~40s

---

## [v1.4.0] - 2026-08-04 — Public Gallery + i18n

> **Public Gallery** (no auth) + **Thai/English i18n** + **landing page**.

### Added
- **Public Gallery** at `/gallery` — shows all `is_public=1 AND status='done'` jobs, no auth required
- **Thai/English i18n** with toggle in header:
  - Default: Thai (per user request)
  - Persists in localStorage
  - All UI text covered (button labels, tooltips, errors)
- **Landing page** redesign — hero section, feature list, CTA buttons
- **`is_public` flag** on jobs (default 0, opt-in via checkbox)

### Changed
- First-visit behavior: auto-create guest user (no signup)
- Header layout: logo + nav + i18n switcher + user menu

### UI
- Modernized color palette (amber-on-dark)
- Better mobile layout
- Loading states for all async actions

---

## [v1.3.0] - 2026-08-04 — Sprint 2 Features

> **Template Preview** + **Compare before/after** + **Smart preflight**.

### Added
- **Template Preview** — 5-second sample video × 21 templates at `/api/templates/{id}/preview`
- **Compare before/after** — split-screen player in job detail page
- **Smart Preflight** — pre-submit check:
  - VRAM: warn if model + 1.9 GB > 6 GB available
  - Time: estimate based on video size + model RTF
  - Disk: warn if upload would push > 90% full
  - Endpoints: `GET /api/preflight`, `POST /api/preflight/warn`

### Performance
- Preview MP4 generation: 2-3s per template (cached)
- Preflight latency: < 100ms (queries nvidia-smi + du)

### Fixed
- **WebSocket through nginx** — single `location /` with `map $http_upgrade $connection_upgrade`

---

## [v1.2.0] - 2026-08-04 — Sprint 1 (WebSocket) and 0

> **WebSocket live progress** + **multi-file drag-drop** + **Retry button** + **Dashboard**.

### Added
- **WebSocket** for real-time progress at `/ws/jobs/{id}`:
  - Auto-reconnect on disconnect
  - JSON frames: `{pct, msg, level, ts}`
  - In-process pub-sub with `publish_threadsafe()`
- **Multi-file drag-drop** upload (up to 10 files at once)
- **Retry button** for `status='error'` jobs
- **Dashboard** with per-user KPIs:
  - Total jobs, done, error, success rate
  - Total output bytes
  - Recent jobs (last 10)
  - Admin: global stats

### Changed
- Engine: per-job memory cleanup (kill ffmpeg, unload whisper, log RAM/VRAM)

### Fixed
- Worker thread leak on long jobs
- Memory growth over time (now bounded by `APP_WHISPER_CACHE_MAX_MODELS=2`)

---

## [v1.1.0] - 2026-08-04 — Sprint 0 (Foundation)

> **Guest mode** + **History page** + **Cue editor** + **Normalize** + **Sprint 1 #1**.

### Added
- **Guest mode** — auto-create anonymous user on first visit, no signup required
- **History page** with:
  - Filter (status, date range, search)
  - Sort (date, size, duration)
  - Bulk delete
  - CSV export
  - Re-run from history
- **Subtitle cue editor** — edit SRT/ASS in browser, re-burn without re-running ASR
- **SRT/VTT export** — download as alternative formats
- **Re-burn** — change template without re-running ASR
- **Normalize setting** — preprocess video (volume/gain) for better ASR results

### Performance
- History page: 50 jobs per page, < 500ms load
- Cue editor: edits saved every 2s (debounced)

---

## [v1.0.0] - 2026-08-04 — Initial Release

> **First production release** — built from scratch in 4 days.

### Added
- **FastAPI app** (8,722 LoC, 40 files):
  - 12 routers, 45 endpoints
  - 5 database tables
  - 6 ASR models (Whisper family)
  - 21 subtitle templates
- **Frontend** (vanilla JS, ~5,500 LoC):
  - 7-step Wizard
  - Hash-based routing
  - WebSocket integration
  - Drag-drop upload
- **Background worker** (single thread, polls DB every 0.5s)
- **Dual DB backend** (SQLite for dev, MySQL for prod)
- **JWT auth** (access + refresh tokens, bcrypt passwords)
- **Personal Access Tokens** (PAT) for CLI/script
- **M3 AI integration** (spellfix, suggest-templates)

### Infrastructure
- **Production**: `https://freesub.cutdee.com` (nginx + Let's Encrypt)
- **Dev**: `https://tt2026online-v3-dev.sj88ai.com`
- **MySQL**: `62.84.178.0:3306` (shared, db=`autosu`)
- **GPU**: RTX 3050 6GB (shared with dubbing)
- **Service**: `autosu-studio.service` (systemd, auto-restart)

### Engineering
- **Strict 5-layer architecture** (HTTP → Services → Core → Data → External)
- **CRLF line endings** bug fixed in engine
- **BOM** stripped before file decode
- **No TTS** (per user request)
- **No Class SSO** (per user request)
- **No VEO** (per user request)

### Documentation
- `README.md` — initial
- `requirements.txt` — pinned dependencies
- `env.prod.example` — config template
- `deploy/systemd/autosu-studio.service` — service unit

---

## Versioning Policy

We follow [Semantic Versioning](https://semver.org/):

- **MAJOR** (1.x → 2.x): Breaking API changes, schema changes
- **MINOR** (1.4 → 1.5): New features, backward compatible
- **PATCH** (1.4.2 → 1.4.3): Bug fixes, backward compatible

When bumping versions:
1. Update `app/main.py` `__version__` constant
2. Update this CHANGELOG (move from "Unreleased" to versioned)
3. Commit: `chore(release): v1.x.y`
4. Tag: `git tag v1.x.y`
5. Deploy

---

## Migration Notes

### v1.3 → v1.4

- `is_public` column added to `jobs` (default 0, no migration needed)
- i18n: existing users see Thai by default (per `TH_DEFAULT=1`)
- Guest users created automatically — no breaking change

### v1.2 → v1.3

- No breaking changes
- New endpoints: `/api/preflight`, `/api/templates/{id}/preview`

### v1.1 → v1.2

- No breaking changes
- New endpoints: `/api/jobs/{id}/ws` (WebSocket subscription)

### v1.0 → v1.1

- **Database migration needed**: add `is_public` column to `jobs` if migrating from v1.0
  ```sql
  ALTER TABLE jobs ADD COLUMN is_public INTEGER NOT NULL DEFAULT 0;
  ```
- History page: no schema change (uses existing `jobs` table)
- Cue editor: no schema change (writes to existing files)

---

## Related Documents

- **README.md** — Quick start
- **PLAN.md** — Roadmap
- **ARCHITECTURE.md** — System architecture
- **DATABASE.md** — Schema
- **RUNBOOK.md** — Operations
- **TROUBLESHOOTING.md** — Issues
- **GLOSSARY.md** — Terms
- **CONTRIBUTING.md** — How to contribute
- **docs/RECIPES/** — How-to guides
