# 📜 AutoSu Studio — Changelog

> **Audience:** End users, integrators, anyone tracking what's changed.
> **Format:** [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — versioned, dated, categorized.
> **Last updated:** 2026-08-09

---

## 📋 Table of Contents

- [v1.5.0 - 2026-08-09 — Performance Optimization (4.73x)](#v150---2026-08-09--performance-optimization-473x)
- [Unreleased](#unreleased)
- [v1.4.2 - 2026-08-05 — Pathumma Production](#v142---2026-08-05--pathumma-production)
- [v1.4.1 - 2026-08-05 — Pathumma Integration](#v141---2026-08-05--pathumma-integration)
- [v1.4.0 - 2026-08-04 — Public Gallery + i18n](#v140---2026-08-04--public-gallery--i18n)
- [v1.3.0 - 2026-08-04 — Sprint 2 Features](#v130---2026-08-04--sprint-2-features)
- [v1.2.0 - 2026-08-04 — Sprint 1 (WebSocket) and 0](#v120---2026-08-04--sprint-1-websocket-and-0)
- [v1.1.0 - 2026-08-04 — Sprint 0 (Foundation)](#v110---2026-08-04--sprint-0-foundation)
- [v1.0.0 - 2026-08-04 — Initial Release](#v100---2026-08-04--initial-release)

---

## [v1.5.0] - 2026-08-09 — Performance Optimization (4.73x)

**Profile → Optimize → Measure** cycle on the real 23.6s Thai workshop video
(`VID_20260519_175048_lens22mm_right.mp4`, 1080x1920, ~46 MB) on the dev box
(`sj88ai`, RTX 2050 4 GB, Ubuntu 26.04).

### End-to-end job time
| Stage | Time | Speedup vs baseline | Speedup vs prev tier |
|---|---|---|---|
| **Baseline** (large-v3 + p4) | 48.0s | 1.00x | — |
| **Tier 1** (medium + p1 + prewarm) | 25.4s | **1.89x** | 1.89x |
| **Tier 2** (adaptive cap + pre-extract audio) | 24.92s | **1.93x** | 1.02x |
| **Tier 3** (Pathumma + CUDNN fallback) | 10.46s | **4.59x** | 2.38x |
| **Tier 3+** (VRAM free opt-out + ASR opts) | **10.16s** | **4.73x** | 1.03x |

### Added (Tier 1-3+)
- **Default model = `medium`** (`app/models/autosu.py` + `app/core/autosu_settings.py`) instead of `large` for the fast path. Set `APP_WHISPER_MODEL=large-v3` (or `APP_FORCE_LARGE_V3=1` for `large`) to opt out.
- **NVENC p1 + tune fastdecode** for the burn step (`app/core/autosu_engine.py:_build_video_encode_args`). Tunable via `APP_BURN_NVENC_PRESET` / `APP_BURN_NVENC_TUNE` env vars. **Note:** `fastdecode` is libx264-only, so the engine now drops `-tune` for `h264_nvenc` and keeps the preset knob only.
- **Pre-warm the faster-whisper model at worker startup** (`app/workers/job_worker.py:run`). Controlled by `APP_PREWARM_MODEL` (default `1`). Saves the 5-6 s cold-load on the first job.
- **Pre-extract audio to 16 kHz mono WAV** in `run_autosu_on_outputs()` (`_extract_audio_for_pipeline()` helper) so both ASR and the burn read the same compact audio instead of re-decoding the source MP4 twice. Cached by stem + pid; opt-out via `APP_DISABLE_PREEXTRACT_AUDIO=1`.
- **Pathumma (Thai-specialized Whisper) auto-selection** in `_extract_cues()`. Triggers when:
  - `settings.model_name` is in `{medium, large, large-v3}` (Tier 1/2 defaults)
  - `settings.language == "th"`
  - `AUTOSU_PATHUMMA_MODELS_DIR` exists on disk
  - `APP_DISABLE_PATHUMMA` is not set
  Falls back to faster-whisper if Pathumma fails to load.
- **Downloaded `biodatlab/whisper-th-medium-combined`** (1.6 GB, 0.76B params) into `/opt/autosu-studio/models/pathumma/` via `huggingface_hub.snapshot_download`. Replaces the unreachable `nectec/Pathumma-whisper-th-large-v3-combined` repo.
- **Greedy decode** (`do_sample=False, num_beams=1`) + **capped `max_new_tokens`** (`min(440, audio_len_s * 30)`) in `_pathumma_transcribe()`. Beam search was wasted compute; the cap prevents generating past audio length.
- **`scripts/bench_faster_whisper.py`** — microbench faster-whisper (cold load vs warm, word_timestamps, VAD, model size, beam_size) for ASR bottleneck profiling.
- **`scripts/tier2_bench.py` / `scripts/tier3_bench.py`** — E2E benchmark scripts that upload a known video, complete with specific settings, poll status, and print a speedup summary vs the 48 s baseline.
- **`scripts/deploy_tier3_install.py`** — bootstraps the dev box venv with `torch`, `transformers`, `accelerate`, `safetensors`, `soundfile`, `librosa`, `sentencepiece` (uses `pip3 install --target=$path/.venv/lib/.../site-packages` because Ubuntu 26.04 ships Python with `ensurepip` disabled).
- **`scripts/download_pathumma.py`** — downloads the Thai Whisper model via `huggingface_hub.snapshot_download` (the standalone `huggingface-cli` is deprecated; use `hf` instead).
- **`scripts/verify_tier3_install.py` / `scripts/test_burn_approaches.py` / `scripts/deploy_and_retest.py` / `scripts/deploy_venv.sh`** — additional dev-loop helpers.

### Fixed (Tier 1-3)
- **`pydantic-settings` env prefix missing** — `app/config.py` had no `env_prefix`, so `APP_WHISPER_MODEL=medium` in `.env` was never bound to the `model_name` field. Added `env_prefix="APP_"` to `SettingsConfigDict`.
- **Field name mismatch** — engine read `settings.model_name` but config defined `whisper_model`. Renamed to `model_name` in both `app/config.py` and the persisted dataclass in `app/core/autosu_settings.py`.
- **`from_dict` defaults stale** — `app/core/autosu_settings.py:from_dict` hard-coded `max_syllables_per_line=1` as the fallback for the persisted JSON. Bumped to `6`. `max_syllables_per_line` dataclass default also bumped from `1` to `6`.
- **`init_schema` migration was not idempotent** — the `conn.executescript(schema)` in `app/db.py` re-ran the full schema on every startup, and `ALTER TABLE jobs ADD COLUMN batch_id` failed with "duplicate column name: batch_id" once the column already existed. Refactored to iterate statements via `_split_statements()` and swallow only "duplicate column" / "already exists" / "duplicate key" errors so re-running ALTERs is a no-op.
- **`-tune fastdecode` rejected by `h264_nvenc`** — engine was passing `tune='fastdecode'` to NVENC, which raised `Undefined constant or missing '(' in 'fastdecode'`. NVENC has its own preset-only quality/speed knob; the `tune` flag is libx264-only. Engine now emits only `-preset` for NVENC.
- **`init_schema` ran `ALTER TABLE … ADD COLUMN batch_id` even on fresh installs**, racing with the in-script schema that already defined `batch_id`. The new statement-by-statement loop with try/except is the fix; redundant ALTERs are now silently ignored.
- **CUDNN cleanup error in `pythainlp.newmm`** — `cudnnFinalize failed` raised during Pathumma inference teardown, killing the job even though the ASR itself succeeded. Added a broad `except Exception` around the pathumma cue-chunking block that falls back to per-segment cues (coarser but correct).

### Changed
- **`app/config.py`** — `model_name: str = "medium"` (was `"large"`); `env_prefix="APP_"` added; field renamed `whisper_model` → `model_name`.
- **`app/models/autosu.py`** — `model_name: str = "medium"` (was `"large"`); `max_syllables_per_line: int = 6` (was `1`).
- **`app/core/autosu_settings.py`** — dataclass defaults: `model_name="medium"`, `max_syllables_per_line=6`, `from_dict` fallback also `6`. `min_cue_dur` raised from `0.3` to `0.5` for better readability on per-syllable chunks.
- **`app/core/autosu_engine.py`** — burn encodes use `h264_nvenc` preset `p1` by default (was `p4`). `pre-burn VRAM free` is now gated behind `APP_FORCE_BURN_VRAM_FREE=1` (was always-on). Tier-2 pre-extract audio helper wired through `run_autosu_on_outputs(audio_path=...)` and `_run_ffmpeg_burn(audio_path=...)` with two-input `-map 0:v:0 -map 1:a:0?` ffmpeg pipeline.
- **`README.md` / `RUNBOOK.md` / `TROUBLESHOOTING.md` / `PLAN.md`** — updated server inventory, dev-box requirements, common-error recipes, and the optimization roadmap.

### Known issues
- `pathumma` cues come back at segment-level granularity only (no word timestamps from the HF generate path). The CUDNN-fallback branches into per-segment cues (8-16 cues for a 23 s clip), which is much more readable than the previous 1-syllable-per-cue default.
- `app/services/ratelimit_service.py:76` still uses `%s` placeholder — broken on SQLite. Workaround in `TROUBLESHOOTING.md` (rewrite to `?` or use MySQL).
- No GPU worker pool, no streaming ASR. Single-GPU serial pipeline. Going below ~10 s on a 23 s clip needs architectural changes (`scripts/tier3_bench.py` is the bench harness if you want to keep iterating).

---

## [Unreleased]

### Added
- **Dev box `sj88ai` (192.168.1.42)** — multi-instance deploy (prod port 55501 + dev port 44441) on Ubuntu 26.04 LTS, Python 3.14, NVIDIA driver 580. See `SERVER.md` for full inventory.
- **SSH key-based deploy** (`id_ed25519_autosu`) — pushed to `sj88@192.168.1.42`; no password prompts needed for routine ops.
- **NOPASSWD sudoers** for `sj88` on dev box — `/etc/sudoers.d/sj88`.
- **Restored `app/models/` package** (user, auth, autosu, job, api_token, webhook, __init__) — files were missing on `i7-8700k` branch (Sprint 5 commit `3fc5cdb` never landed). Both `/healthz` and `/api/auth/guest` now return 200.
- **End-to-end UI E2E** (`scripts/ui_e2e_test.py`, `scripts/ui_playback_v2.py`) — Playwright tests that drive the SPA through guest login → upload → job → compare-before/after. Verifies Thai subtitles render correctly in the burned video.

### Changed
- README "Server Access" section now describes the real `sj88ai` hardware (RTX 2050 4 GB, 6.6 GB RAM, Ubuntu 26.04) instead of stale prod-only values.
- README "Tech Stack" notes Python 3.14 / FastAPI 0.141 / ffmpeg 8.0 / NVIDIA driver 580 on the dev box.
- **Performance**: with v1.5.0 the 23.6 s Thai workshop clip completes in ~10.2 s on `sj88ai` (down from 48 s baseline = 4.73x). Documented in `README.md` performance section.

### Known issues
- `app/services/ratelimit_service.py:76` uses `%s` placeholder which fails on SQLite (only MySQL placeholder translation is wired in `app/db.py._mysql_translate`). Workaround: stick to MySQL backend, or rewrite that line to `?` placeholders. See `TROUBLESHOOTING.md`.
- No nginx/certbot on `sj88ai` yet — backend is LAN-only. Use Tailscale serve or Cloudflare Tunnel for external access.
- No MySQL client on `sj88ai` — both instances use SQLite (`/opt/autosu-studio/data/autosu.db`).
- v1.5.0 measured speedup is for 4 GB VRAM (RTX 2050). On 6 GB+ (RTX 3050+) the pre-burn VRAM free is needed to avoid OOM — set `APP_FORCE_BURN_VRAM_FREE=1` there.

### Planned
- Sprint 5 features per `PLAN.md`:
  - PWA (installable + offline shell)
  - Email notifications
  - Webhooks (job.done, job.error) — already wired in router, needs UI
  - Cue editor v2
  - Prometheus metrics
  - Audit log
- Tier 4 (architectural) optimizations:
  - GPU worker pool (parallel upload + ASR)
  - Streaming ASR (start before upload completes)
  - GPU-side pre-render ASS → image overlay (alternative to live ASS filter)

---

---

## [Unreleased]

### Added
- **Dev box `sj88ai` (192.168.1.42)** — multi-instance deploy (prod port 55501 + dev port 44441) on Ubuntu 26.04 LTS, Python 3.14, NVIDIA driver 580. See `SERVER.md` for full inventory.
- **SSH key-based deploy** (`id_ed25519_autosu`) — pushed to `sj88@192.168.1.42`; no password prompts needed for routine ops.
- **NOPASSWD sudoers** for `sj88` on dev box — `/etc/sudoers.d/sj88`.
- **Restored `app/models/` package** (user, auth, autosu, job, api_token, webhook, __init__) — files were missing on `i7-8700k` branch (Sprint 5 commit `3fc5cdb` never landed). Both `/healthz` and `/api/auth/guest` now return 200.

### Changed
- README "Server Access" section now describes the real `sj88ai` hardware (RTX 2050 4 GB, 6.6 GB RAM, Ubuntu 26.04) instead of stale prod-only values.
- README "Tech Stack" notes Python 3.14 / FastAPI 0.141 / ffmpeg 8.0 / NVIDIA driver 580 on the dev box.

### Known issues
- `app/services/ratelimit_service.py:76` uses `%s` placeholder which fails on SQLite (only MySQL placeholder translation is wired in `app/db.py._mysql_translate`). Workaround: stick to MySQL backend, or rewrite that line to `?` placeholders. See `TROUBLESHOOTING.md`.
- No nginx/certbot on `sj88ai` yet — backend is LAN-only. Use Tailscale serve or Cloudflare Tunnel for external access.
- No MySQL client on `sj88ai` — both instances use SQLite (`/opt/autosu-studio/data/autosu.db`).

### Planned
- Sprint 5 features per `PLAN.md`:
  - PWA (installable + offline shell)
  - Email notifications
  - Webhooks (job.done, job.error)
  - Cue editor v2
  - API rate limit per user
  - Prometheus metrics
  - Audit log

---

## [v1.4.2] - 2026-08-05 — Pathumma Production

> **Pathumma fully production-ready** with all known bugs fixed, comprehensive docs.

### Added
- **User manual** at `https://<prod-domain>/manual/` (20 sections, 18 screenshots)
- **Project proposal** at `https://<prod-domain>/proposal/` (22 sections, 16 screenshots)
- **Full handoff package** with server credentials, systemd units, nginx configs, cron scripts
- **Nginx SSL config** for `<prod-domain>` (was HTTP-only before)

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
- **Production**: `https://<prod-domain>` (nginx + Let's Encrypt)
- **Dev**: `https://<dev-domain>`
- **MySQL**: `<mysql-host>:3306` (shared, db=`autosu`)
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
