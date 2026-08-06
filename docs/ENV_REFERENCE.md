# 🔧 Environment Variables — Complete Reference

> **Audience:** DevOps, SRE, anyone configuring AutoSu Studio in `.env` or systemd unit.
> **Last updated:** 2026-08-05
> **Source of truth:** `app/config.py:33-199` (pydantic-settings `Settings`) + legacy `os.getenv` calls in `app/core/autosu_engine.py`.
> **AiSub production overlay:** `aisub.cutdee.com` uses the fail-closed values in [`../env.prod.example`](../env.prod.example): loopback port `55502`, explicit host/CORS allowlists, and guest/gallery/webhooks/realtime disabled.

---

## 📋 Table of Contents

1. [Quick reference](#quick-reference)
2. [Naming conventions](#naming-conventions)
3. [Server](#server)
4. [Database](#database)
5. [Auth & security](#auth--security)
6. [CORS](#cors)
7. [FFmpeg](#ffmpeg)
8. [Whisper / Pathumma](#whisper--pathumma)
9. [M3 spellfix](#m3-spellfix)
10. [Worker](#worker)
11. [Retention](#retention)
12. [Uploads](#uploads)
13. [Legacy engine vars](#legacy-engine-vars)
14. [Production guardrails](#production-guardrails)

---

## Quick reference

The full `.env.example` is the canonical starter. This doc explains **what each var does, valid ranges, and side effects** — the things the comments in `.env.example` can't fit.

---

## Naming conventions

Three namespaces co-exist:

| Prefix | Read by | Notes |
|---|---|---|
| `APP_*` | `app/config.py` (pydantic-settings, typed) | **Preferred.** Validated, typed, env-file auto-loaded |
| `<bare>` (e.g. `AUTH_SECRET`, `FFMPEG_PATH`) | `app/config.py` via `AliasChoices` | Aliases for backward compat with older deployments |
| `AUTOSU_*` | `app/core/autosu_engine.py` directly (`os.getenv`) | Legacy — engine was ported from an older repo that didn't use pydantic |

**Rule of thumb:** use the `APP_*` form unless you're reading a doc that explicitly names the legacy `AUTOSU_*` form. Both work; pydantic-settings picks the first match.

If a var has both `APP_X` and bare `X` aliases (e.g. `APP_AUTH_SECRET` and `AUTH_SECRET`), setting either works — they map to the same `Settings.auth_secret` field.

---

## Server

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_ENV` | str | `"development"` | `production` triggers `validate_runtime_security` (see [Production guardrails](#production-guardrails)) |
| `APP_HOST` | str | `"0.0.0.0"` | uvicorn bind address. Use `127.0.0.1` if behind nginx |
| `APP_PORT` | int | `55501` | uvicorn bind port |
| `APP_RELOAD` | bool | `false` | `APP_RELOAD=1` enables uvicorn auto-reload (dev only) |
| `APP_ALLOW_UNSAFE_PATHS` | bool | `false` | Disable path-sandbox checks in `/api/normalize/probe` and similar |
| `PUBLIC_BASE_URL` | str | `""` | Canonical external URL (AiSub production: `https://aisub.cutdee.com`) |
| `TRUSTED_HOSTS` | str | `"*"` | Comma-separated. `*` allows all. Production must set explicitly |
| `WORKER_ENABLED` | bool | `true` | Set `false` to run a stateless API-only instance (no engine worker) |
| `APP_LOG_LEVEL` | str | `"INFO"` | Python logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR` |

---

## Database

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_DB_PATH` / `DB_PATH` | path | `<project>/data/autosu.db` | SQLite file path |
| `DB_BACKEND` | str | `"sqlite"` | `sqlite` or `mysql` |
| `DB_HOST` | str | `"127.0.0.1"` | MySQL only |
| `DB_PORT` | int | `3306` | MySQL only |
| `DB_USER` | str | `"autosu"` | MySQL only |
| `DB_PASSWORD` | str | `""` | MySQL only |
| `DB_NAME` | str | `"autosu"` | MySQL only |
| `DB_POOL_SIZE` | int | `10` | MySQL PooledDB max active connections |

See [DATABASE.md](../../DATABASE.md) for schema details, [scripts/migrate_sqlite_to_mysql.py](../../scripts/migrate_sqlite_to_mysql.py) for migration.

---

## Auth & security

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_AUTH_SECRET` / `AUTH_SECRET` | str | `"autosu-studio-change-me-in-production"` | **JWT signing key (HS256)**. **Production requires ≥48 chars** (see guardrails) |
| `APP_AUTH_ACCESS_TTL_SEC` / `AUTH_ACCESS_TTL_SEC` | int | `900` (15 min) | JWT access token lifetime |
| `APP_AUTH_REFRESH_TTL_SEC` / `AUTH_REFRESH_TTL_SEC` | int | `2592000` (30 days) | Refresh token lifetime |
| `APP_BCRYPT_ROUNDS` / `BCRYPT_ROUNDS` | int | `12` | Password hashing cost. `14` for prod if CPU allows |
| `AUTH_REQUIRED` | bool | `true` | If `false`, all endpoints accept anonymous users (with implicit guest) |
| `GUEST_ENABLED` | bool | `false` | Enable `POST /api/auth/guest` (no-signup instant access) |
| `GALLERY_ENABLED` | bool | `false` | Enable public `/api/gallery/recent` (no-auth showcase) |
| `WEBHOOKS_ENABLED` | bool | `false` | Master switch for `/api/me/webhooks/*` (see [WEBHOOKS.md](WEBHOOKS.md)); must remain `false` on current AiSub production |

---

## CORS

| Var | Type | Default | Effect |
|---|---|---|---|
| `CORS_ORIGINS` | str | `"*"` | Comma-separated list of allowed origins. `*` = all. Production must be explicit |

AiSub production: `CORS_ORIGINS=https://aisub.cutdee.com`

---

## FFmpeg

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_FFMPEG_PATH` / `FFMPEG_PATH` | str | `""` (auto-detect) | Override ffmpeg executable path. Empty = search bundled dirs then `$PATH` |
| `APP_FFPROBE_PATH` / `FFPROBE_PATH` | str | `""` (auto-detect) | Same for ffprobe |
| `APP_FFMPEG_GLOBAL_MAX` / `FFMPEG_GLOBAL_MAX` | int | `3` | Max concurrent ffmpeg processes (semaphore in `ffmpeg_guard.py`) |
| `APP_FFMPEG_CMD_TIMEOUT_SEC` | int | `3600` | Per-ffmpeg-call hard timeout (seconds) |
| `APP_FFMPEG_CMD_TAIL_LINES` | int | `200` | Lines of ffmpeg output retained in error message |
| `APP_FFMPEG_CMD_LOG_LINES` | int | `200` | Lines of ffmpeg output streamed to log callback |
| `APP_FFMPEG_PROBE_TIMEOUT_SEC` | float | `30` | Timeout for `ffmpeg -encoders` probe (encoder support cache) |
| `APP_FORCE_VIDEO_ENCODER` / `FORCED_VIDEO_ENCODER` / `APP_FORCED_VIDEO_ENCODER` | str | `""` | Force encoder: `h264_nvenc`, `libx264`. Empty = auto (try `h264_nvenc` then `libx264`) |
| `APP_ENABLE_HWACCEL_DECODE` | bool | `false` | Inject `-hwaccel cuda` into decode path when using NVENC encoder |

See [docs/ENGINE.md](ENGINE.md#encoder-chain-resolution) for encoder chain resolution logic.

---

## Whisper / Pathumma

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_WHISPER_MODEL` / `WHISPER_MODEL` | str | `"large"` | `tiny`, `base`, `small`, `medium`, `large`, `pathumma` |
| `APP_SUBTITLE_MODEL_ALLOWLIST` / `SUBTITLE_MODEL_ALLOWLIST` | CSV | `"*"` | Production ต้องระบุชัดเจนและต้องรวม `WHISPER_MODEL`; AiSub รอบแรกใช้ `small` เท่านั้น |
| `APP_WHISPER_MODELS_DIR` / `WHISPER_MODELS_DIR` | path | `<project>/models/whisper` | Where openai-whisper stores/loads `.pt` checkpoints |
| `APP_WHISPER_UNLOAD_AFTER_RUN` / `WHISPER_UNLOAD_AFTER_RUN` | bool | `true` | Release all cached models after each job (`autosu_release_all`) |
| `APP_WHISPER_CACHE_MAX_MODELS` / `WHISPER_CACHE_MAX_MODELS` | int | `2` | Hard cap; oldest idle evicted |
| `APP_WHISPER_IDLE_UNLOAD_SECONDS` / `APP_WHISPER_IDLE_UNLOAD_SEC` / `WHISPER_IDLE_UNLOAD_SECONDS` | float | `300` | Seconds of idle before model is freed |
| `APP_WHISPER_SWEEP_INTERVAL_SEC` | float | `30` | Min seconds between cache sweeps (perf guard) |
| `PATHUMMA_MODELS_DIR` | path | `<project>/models/pathumma` | HF snapshot dir for `nectec/Pathumma-whisper-th-large-v3` |

Pathumma doesn't have its own idle-unload — see [ENGINE.md](ENGINE.md#whisper-model-cache) caveat.

Download command for Pathumma:
```bash
python -c "from huggingface_hub import snapshot_download; snapshot_download('nectec/Pathumma-whisper-th-large-v3', local_dir='./models/pathumma')"
```

---

## M3 spellfix

All of these are read by the engine via `os.getenv` directly (legacy namespace).

| Var | Type | Default | Effect |
|---|---|---|---|
| `SPELLFIX_ENABLED` / `AUTOSU_MINIMAX_SPELLFIX_ENABLED` | bool | `false` | One fail-closed master switch shared by UI capability and engine stage |
| `MINIMAX_API_KEY` | str | `""` | **Required** for spellfix. Get from `https://platform.minimax.io` |
| `MINIMAX_BASE_URL` | str | `"https://api.minimax.io"` | API endpoint |
| `MINIMAX_MODEL` | str | `"MiniMax-M3"` | Model name (1M context, agentic) |
| `MINIMAX_API_STYLE` | str | `"openai"` | `openai` (default) or `anthropic` |
| `AUTOSU_MINIMAX_TIMEOUT_SEC` | float | `60` | Per-request timeout |
| `AUTOSU_MINIMAX_TEMPERATURE` | float | `0.15` | Sampling temperature |
| `AUTOSU_MINIMAX_TOP_P` | float | `0.95` | Top-p sampling |
| `AUTOSU_MINIMAX_MAX_COMPLETION_TOKENS` | int | `1024` | Max tokens per response (M3 default 2048) |
| `AUTOSU_MINIMAX_SPELLFIX_BATCH_SIZE` | int | `40` | Cues per M3 request |
| `AUTOSU_MINIMAX_MAX_RETRIES` | int | `3` | Retries on 429/5xx/network |
| `AUTOSU_MINIMAX_RETRY_DELAY` | float | `0.8` | Base delay; doubled per attempt (exponential backoff) |
| `AUTOSU_MINIMAX_PROMPT_CACHE` | bool | `1` | Use M3 prompt caching (`cache_control: ephemeral`, $0.14/M read) |

`SPELLFIX_API_KEY` and `MINIMAX_API_KEY` are aliases of the same typed setting. The UI capability and engine both read that setting, so adding a provider key cannot bypass `SPELLFIX_ENABLED=false`.

---

## Worker

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_WORKER_MAX_CONCURRENCY` / `WORKER_MAX_CONCURRENCY` | int | `1` | Reserved for future worker pool. Current implementation is single-threaded |
| `APP_WORKER_POLL_INTERVAL` / `WORKER_POLL_INTERVAL` | float | `1.0` | Seconds between DB polls for pending jobs |
| `APP_STALE_JOB_RECOVERY_MINUTES` / `STALE_JOB_RECOVERY_MINUTES` | int | `30` | Startup: mark `running` jobs older than N min as `error` |

---

## Retention

| Var | Type | Default | Effect |
|---|---|---|---|
| `APP_OUTPUT_RETENTION_MINUTES` / `OUTPUT_RETENTION_MINUTES` | int | `1440` (24h) | Output MP4s older than this are eligible for cleanup |
| `APP_INPUT_RETENTION_HOURS` / `INPUT_RETENTION_HOURS` | int | `0` (forever) | Input files cleanup. `0` = never delete |

---

## Uploads

| Var | Type | Default | Effect |
|---|---|---|---|
| `UPLOAD_MAX_BYTES` | int | `524288000` (500 MB) | Per-file upload hard cap. 413 if exceeded |
| `UPLOAD_CHUNK_BYTES` | int | `8388608` (8 MB) | Per-chunk size in chunked upload protocol |

These are validated by `pydantic.Field(ge=1024, le=32*1024*1024)` for chunk size — anything outside [1KB, 32MB] is rejected at startup.

---

## Legacy engine vars

These are read by `app/core/autosu_engine.py` only via `os.getenv` — they're NOT in `Settings`. Setting them in `.env` works, but they're not type-checked.

| Var | Type | Default | Read in |
|---|---|---|---|
| `APP_AUTOSU_FFMPEG_TIMEOUT_SEC` | float | `3600` | `_run_ffmpeg_cmd` (legacy fallback path, when not using `app/core/ffmpeg.py`) |
| `APP_AUTOSU_FFMPEG_PROBE_TIMEOUT_SEC` | float | `30` | `_ffmpeg_supports_encoder` |
| `AUTOSU_FFMPEG_BIN` | str | `"ffmpeg"` | `_pathumma_transcribe` (16kHz WAV conversion) |
| `AUTOSU_MINIMAX_*` | — | — | All M3 vars above are read by `_minimax_spellfix_batch` |

If you set both `APP_*` and the matching `AUTOSU_*` to **different values**, the engine behavior is: legacy `AUTOSU_*` wins for engine code, `APP_*` wins for app code. Avoid this — pick one namespace.

---

## Production guardrails

`Settings.validate_runtime_security` (`config.py:176-199`) runs at import time when `APP_ENV=production` (or `prod`) and **refuses to start** if any of these fail:

| Requirement | Env var | Failure |
|---|---|---|
| Non-default `AUTH_SECRET` | `APP_AUTH_SECRET` | `ValueError` — must be ≥48 chars and not in the known-weak list |
| Explicit `CORS_ORIGINS` | `CORS_ORIGINS` | `ValueError` — `*` not allowed |
| Explicit `TRUSTED_HOSTS` | `TRUSTED_HOSTS` | `ValueError` — `*` not allowed |
| Optional public/delivery features off | `GUEST_ENABLED`, `GALLERY_ENABLED`, `WEBHOOKS_ENABLED`, `REALTIME_ENABLED` | `ValueError` — current production build requires all four to be `false` |

Known-weak secrets (rejected in production):
- `""` (empty)
- `"autosu-studio-change-me-in-production"`
- `"autosu-studio-change-me-please-this-is-not-secure"`
- `"change-me"`

The `.env.example` ships with a weak default for **local dev only**. Before deploying, generate a real secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Then set `APP_AUTH_SECRET=<that-value>` in your `.env` and `systemctl restart autosu-studio`.
