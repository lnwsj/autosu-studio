# 🏛️ AutoSu Studio — System Architecture

> **Audience:** Developers, SRE, architects who need to understand how the system fits together.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [High-Level Overview](#high-level-overview)
2. [Layer Architecture](#layer-architecture)
3. [Request Lifecycle](#request-lifecycle)
4. [Data Flow Diagrams](#data-flow-diagrams)
5. [Component Reference](#component-reference)
6. [Dependency Graph](#dependency-graph)
7. [Process Model](#process-model)
8. [External Integrations](#external-integrations)
9. [Storage Layout](#storage-layout)
10. [Network Architecture](#network-architecture)
11. [Failure Modes & Recovery](#failure-modes--recovery)
12. [Design Principles](#design-principles)

---

## High-Level Overview

AutoSu Studio is a **monolithic FastAPI application** with an **in-process background worker thread**. It serves both a web UI and a REST API from the same process. The application has two main concerns:

1. **Membership System** — authentication, authorization, dashboard
2. **Subtitle System** — video upload, ASR, subtitle generation, video burn

Both are integrated into a single user-facing wizard-driven experience.

```
┌────────────────────────────────────────────────────────────┐
│                  Browser (vanilla JS)                      │
│  index.html + app.js + app.css + i18n.js                   │
└────────────────────────┬───────────────────────────────────┘
                         │ HTTPS (Let's Encrypt via nginx)
                         ▼
┌────────────────────────────────────────────────────────────┐
│                    nginx 1.24                              │
│  - /manual/    → /var/www/manual/  (static)               │
│  - /proposal/  → /var/www/proposal/ (static)              │
│  - /ws/jobs/   → proxy (WebSocket upgrade)                │
│  - /api/*      → proxy                                    │
│  - /           → proxy → FastAPI                          │
└────────────────────────┬───────────────────────────────────┘
                         │ HTTP (loopback)
                         ▼
┌────────────────────────────────────────────────────────────┐
│                  FastAPI Application                       │
│  ┌─────────────────────┐    ┌─────────────────────────┐  │
│  │   HTTP Layer         │    │  Background Worker      │  │
│  │   (uvicorn, async)   │◄──►│  (thread, queue=1)      │  │
│  │   45 endpoints       │    │  ASR + burn pipeline    │  │
│  └─────────┬────────────┘    └──────────┬──────────────┘  │
│            │                             │                 │
│            ▼                             ▼                 │
│  ┌──────────────────────────────────────────────────────┐  │
│  │              Service Layer (auth, jobs)              │  │
│  │  - Business logic                                    │  │
│  │  - DB queries                                        │  │
│  │  - Event publishing                                  │  │
│  └──────────────────────┬───────────────────────────────┘  │
└─────────────────────────┼──────────────────────────────────┘
                          │
        ┌─────────────────┼──────────────────┐
        ▼                 ▼                  ▼
   ┌────────┐        ┌──────────┐      ┌────────────┐
   │ MySQL  │        │ Filesystem│      │  GPU      │
   │ 8.0    │        │ uploads/  │      │ RTX 3050  │
   │        │        │ outputs/  │      │ 6GB VRAM  │
   │        │        │ models/   │      │           │
   └────────┘        └──────────┘      └───────────┘
```

---

## Layer Architecture

The application follows a **strict 5-layer architecture** (top-down dependencies only):

```
┌──────────────────────────────────────────────────┐
│ Layer 1: HTTP / API                               │
│ (FastAPI routes in app/routers/*.py)              │
│ - Request validation                              │
│ - Auth checks                                     │
│ - Response shaping                                │
│ - Calls Services                                  │
└────────────────────┬─────────────────────────────┘
                     ▼
┌──────────────────────────────────────────────────┐
│ Layer 2: Services                                 │
│ (app/services/*.py)                               │
│ - Business logic                                  │
│ - DB transactions                                 │
│ - Event logging                                   │
│ - Job orchestration                               │
└────────────────────┬─────────────────────────────┘
                     ▼
┌──────────────────────────────────────────────────┐
│ Layer 3: Core / Domain                            │
│ (app/core/*.py)                                   │
│ - ASR engine (Whisper, Pathumma)                  │
│ - Subtitle burn (ffmpeg)                          │
│ - Settings (templates, models)                    │
│ - Pure logic, no I/O                              │
└────────────────────┬─────────────────────────────┘
                     ▼
┌──────────────────────────────────────────────────┐
│ Layer 4: Data / Infrastructure                    │
│ (app/db.py, app/workers/*.py, app/realtime.py)    │
│ - DB adapter (SQLite/MySQL)                       │
│ - Background worker (queue + thread)              │
│ - WebSocket pub-sub                                │
└────────────────────┬─────────────────────────────┘
                     ▼
┌──────────────────────────────────────────────────┐
│ Layer 5: External                                 │
│ - MySQL, ffmpeg, GPU (CUDA), HF transformers      │
│ - M3 API (spellfix, suggest-templates)            │
│ - File system                                     │
└──────────────────────────────────────────────────┘
```

### Layer Rules

| Rule | Why |
|---|---|
| Layer N can only call Layer N+1, N+2, ... | Prevents circular deps |
| No layer-skipping | Easier to test/reason about |
| Core layer is pure (no I/O) | Testable without mocks |
| HTTP layer is thin (parse, call service) | Business logic in services |
| Services own DB transactions | Consistent data state |

### What's Where

| Layer | Files | Purpose |
|---|---|---|
| **HTTP/API** | `app/main.py`, `app/routers/*.py`, `app/deps.py` | Receive requests, validate, dispatch |
| **Services** | `app/services/auth_service.py`, `app/services/job_service.py`, `app/services/autosu_service.py` | Business logic |
| **Core** | `app/core/autosu_engine.py`, `app/core/autosu_settings.py`, `app/core/ffmpeg.py`, `app/core/ffmpeg_guard.py`, `app/core/normalize_engine.py` | Pure logic |
| **Data** | `app/db.py`, `app/workers/job_worker.py`, `app/realtime.py`, `app/models/*.py` | DB, queue, events |
| **External** | `MySQL`, `ffmpeg`, `CUDA`, `transformers`, `httpx` (M3 API) | Third-party |

---

## Request Lifecycle

### Example: POST /api/jobs/{id}/rerun

```
1. Browser sends request
   POST /api/jobs/abc-123/rerun
   Cookie/Header: Authorization: Bearer <jwt>
                    │
2. nginx receives
   - Terminates TLS
   - Forwards to http://127.0.0.1:55501/api/jobs/abc-123/rerun
                    │
3. FastAPI routing
   - Matches `POST /api/jobs/{job_id}/rerun` in app/routers/jobs.py
   - FastAPI extracts: job_id="abc-123"
                    │
4. Dependency injection
   - `Depends(get_current_user)` runs
     - Reads Authorization header
     - Verifies JWT signature
     - Loads user from DB
     - Returns user dict (or raises 401)
                    │
5. Pydantic validation
   - Validates any request body
   - Returns 422 on error
                    │
6. Route handler
   ```python
   @router.post("/{job_id}/rerun")
   async def rerun_job(job_id: str, user: dict = Depends(get_current_user)):
       job = job_service.rerun_job(job_id, user_id=int(user["id"]))
       return {"job_id": job.id, "status": job.status}
   ```
                    │
7. Service layer (job_service.rerun_job)
   - Loads old job from DB
   - Validates ownership
   - Inserts new job row (status=pending)
   - Inserts initial event
   - Returns new JobOut
                    │
8. DB layer (app/db.py)
   - Translates placeholders (? → %s for MySQL)
   - Executes query via PyMySQL connection
   - Returns row as dict
                    │
9. Response
   - Pydantic serializes JobOut to JSON
   - FastAPI sends 200 OK
                    │
10. Browser receives
    - Renders job in UI
    - Triggers WebSocket subscription to /ws/jobs/{new_id}
```

### Background Job Lifecycle

```
User submits job
        │
        ▼
job_service.create_autosu_job() → DB INSERT (status=pending)
        │
        ▼
JobWorker thread polls every 0.5s
        │
        ▼
[If pending, claimed atomically]
   - UPDATE jobs SET status=running, started_at=now()
   - WHERE id=X AND status=pending
        │
        ▼
job_service.append_event("Engine start")
        │
        ▼
[Run engine.run_autosu_on_outputs()]
   ├─ For each input video:
   │   ├─ _extract_cues() → ASR (Pathumma/Whisper)
   │   │   ├─ Load model (cache)
   │   │   ├─ ffmpeg MP4 → WAV
   │   │   ├─ HF generate
   │   │   ├─ pythainlp word_tokenize
   │   │   └─ Distribute + group cues
   │   │
   │   ├─ [Optional] _apply_minimax_spellfix()
   │   │   └─ HTTP POST to M3 API (batch 40)
   │   │
   │   ├─ _write_srt() → save .srt
   │   │
   │   ├─ _write_ass() → save .ass
   │   │
   │   └─ _run_ffmpeg_burn()
   │       └─ subprocess ffmpeg -i input -vf "subtitles=..." output
   │
   └─ Update progress events
        │
        ▼
job_service.complete_job() → status=done
        │
        ▼
Worker polls again, no more pending jobs
```

---

## Data Flow Diagrams

### 1. Upload + Create Job

```
[User]                  [API]                   [Worker]                [DB]
   │                       │                        │                     │
   │ POST /uploads/init    │                        │                     │
   ├──────────────────────►│ INSERT (upload session)│                     │
   │                       ├──────────────────────────────────────────────►│
   │                       │◄─────────────────────────────────────────────┤
   │ {upload_id}           │                        │                     │
   │◄──────────────────────┤                        │                     │
   │                       │                        │                     │
   │ POST /chunk × N       │                        │                     │
   ├──────────────────────►│ Save to disk           │                     │
   │                       │ (chunk_000.part, etc.) │                     │
   │                       │                        │                     │
   │ POST /complete        │                        │                     │
   ├──────────────────────►│ Reassemble chunks      │                     │
   │                       │ Move to /uploads/uid/jid/file                  │
   │                       │ INSERT job (pending)   │                     │
   │                       ├──────────────────────────────────────────────►│
   │ {job_id}              │                        │                     │
   │◄──────────────────────┤                        │                     │
   │                       │                        │                     │
   │                       │ Worker poll            │                     │
   │                       ├───────────────────────►│ SELECT pending      │
   │                       │                        ├────────────────────►│
   │                       │                        │                     │
   │                       │ (Worker claims)        │                     │
   │                       │ UPDATE status=running  │                     │
   │                       ├──────────────────────────────────────────────►│
   │                       │                        │                     │
```

### 2. Real-time Progress (WebSocket)

```
[Browser]                       [API Thread]               [Worker Thread]
   │                                 │                            │
   │ WS connect /ws/jobs/{id}        │                            │
   ├────────────────────────────────►│ Register subscriber        │
   │                                 │ (in-process dict)          │
   │                                 │                            │
   │                                 │ Engine emits event         │
   │                                 │ job_service.append_event() │
   │                                 │                            │
   │                                 │ append_event() also calls  │
   │                                 │ realtime.publish()         │
   │                                 │                            │
   │                                 │ publish_threadsafe() ────►│
   │                                 │                            │
   │ WS frame {pct: 30, msg: "..."}   │                            │
   │◄────────────────────────────────┤                            │
   │                                 │                            │
   │ update progress bar              │                            │
```

### 3. ASR + Burn Pipeline

```
[Worker]                [GPU]                [M3 API]              [ffmpeg]
   │                      │                     │                    │
   │ Load model           │                     │                    │
   ├─────────────────────►│                     │                    │
   │                      │                     │                    │
   │ ffmpeg convert       │                     │                    │
   │ MP4 → WAV 16kHz      │                     │                    │
   ├───────────────────────────────────────────────────────────────►│
   │◄───────────────────────────────────────────────────────────────┤
   │                      │                     │                    │
   │ transcribe()         │                     │                    │
   ├─────────────────────►│                     │                    │
   │                      │ HF generate          │                    │
   │◄─────────────────────┤ (forced_decoder_ids) │                   │
   │ {text, segments}     │                     │                    │
   │                      │                     │                    │
   │ pythainlp newmm      │                     │                    │
   │ word_tokenize        │                     │                    │
   │                      │                     │                    │
   │ [Optional spellfix]  │                     │                    │
   ├─────────────────────────────────────────────►│                    │
   │ {corrected_cues}     │                     │                    │
   │◄─────────────────────────────────────────────┤                    │
   │                      │                     │                    │
   │ _write_srt + _write_ass                    │                    │
   │                      │                     │                    │
   │ ffmpeg burn          │                     │                    │
   ├───────────────────────────────────────────────────────────────►│
   │ -vf "subtitles=file.ass"                   │                    │
   │ -c:v libx264 -c:a copy                    │                    │
   │◄───────────────────────────────────────────────────────────────┤
   │ {output.mp4}         │                     │                    │
```

---

## Component Reference

### 1. HTTP Layer (`app/routers/*.py`)

12 routers, 45 endpoints, grouped by concern:

| Router | Endpoints | Responsibility |
|---|---|---|
| `auth.py` | 7 | Register, login, guest, refresh, logout, me |
| `uploads.py` | 4 | Chunked upload init/chunk/complete/abort |
| `jobs.py` | 16 | Create, list, get, cancel, delete, rerun, reburn, cues, events, download, export |
| `autosu.py` | 5 | Templates, settings, runtime, suggest-templates |
| `preflight.py` | 2 | VRAM check + warn |
| `normalize.py` | 5 | Video normalize probe/preview/run |
| `preview.py` | 1 | Template preview MP4 |
| `dashboard.py` | 3 | User stats, recent, admin |
| `gallery.py` | 3 | Public gallery |
| `api_tokens.py` | 3 | Personal access tokens |
| `health.py` | 3 | /healthz, /version, /api/stats |
| `ws.py` | 1 | WebSocket /ws/jobs/{id} |

### 2. Service Layer (`app/services/*.py`)

| Service | Responsibility |
|---|---|
| `auth_service.py` | User CRUD, password hashing (bcrypt), JWT issue/verify, refresh token rotation |
| `job_service.py` | Job CRUD, state transitions, event append, claim/release, rerun, reburn |
| `autosu_service.py` | Template management, AI suggest-templates (M3) |

### 3. Core Layer (`app/core/*.py`)

The biggest file is `autosu_engine.py` (2,090 LoC, 67 functions):

| Module | Purpose |
|---|---|
| `autosu_engine.py` | Main pipeline: extract cues → spellfix → ASS → burn |
| `autosu_settings.py` | 21 templates, settings dataclass, from_dict |
| `ffmpeg.py` | ffmpeg wrapper (probe, encode, run with timeout) |
| `ffmpeg_guard.py` | GPU slot manager (max concurrent ffmpeg) |
| `normalize_engine.py` | Audio gain/volume normalization |

Key functions in engine:
- `run_autosu_on_outputs()` — entry point, loops over inputs
- `_extract_cues()` — dispatches to whisper or pathumma
- `_extract_cues_pathumma()` — Pathumma-specific (HF transformers)
- `_extract_cues_whisper()` — Whisper path (openai-whisper)
- `_apply_minimax_spellfix()` — M3 batch spellfix
- `_write_srt()`, `_write_ass()` — output file writers
- `_run_ffmpeg_burn()` — actual ffmpeg subprocess
- `_thai_segment_chunks()` — pythainlp tokenization

### 4. Data Layer (`app/db.py`, 537 LoC)

Adapter pattern — supports both SQLite and MySQL with placeholder translation:

```python
# SQLite: ?, MySQL: %s
# Auto-translate in app/db.py before each query
```

**Dual backend selection:**
- `DB_BACKEND=sqlite` → uses `data/autosu.db` (file-based, dev)
- `DB_BACKEND=mysql` → uses PyMySQL to `62.84.178.0:3306/autosu`

### 5. Worker (`app/workers/job_worker.py`, 415 LoC)

In-process background thread:
- Polls DB every 0.5s for `pending` jobs
- Atomic claim with `UPDATE ... WHERE status=pending`
- Runs engine in worker thread (not event loop — blocks)
- Publishes progress to WebSocket
- Single concurrent job (`APP_WORKER_MAX_CONCURRENCY=1`)

Why single concurrency? VRAM budget = 6 GB. Pathumma uses 2.3 GB. Running 2 jobs would OOM.

---

## Dependency Graph

```
app/main.py
├── app/routers/*  (12 files, all imported)
│   ├── app/deps.py → app/services/auth_service
│   └── app/models/* (Pydantic)
├── app/workers/job_worker.py
│   ├── app/services/job_service
│   ├── app/core/autosu_engine
│   │   ├── app/core/ffmpeg
│   │   ├── app/core/ffmpeg_guard
│   │   ├── app/core/autosu_settings
│   │   ├── app/core/normalize_engine
│   │   ├── whisper (openai-whisper)
│   │   ├── transformers (HF)
│   │   ├── pythainlp
│   │   ├── httpx (M3)
│   │   └── soundfile, librosa
│   ├── app/realtime.py
│   └── app/db.py
└── app/db.py (init_schema on startup)
```

**Critical paths:**
- All routers → services → core
- Engine depends on EVERYTHING (largest, most complex file)
- No circular imports (strict layering)

---

## Process Model

### Single Process

The application runs as **ONE uvicorn process** that:
1. Serves HTTP/WebSocket (async, FastAPI event loop)
2. Runs background worker (single thread, blocks event loop briefly per poll)

### Process Tree

```
python main.py (uvicorn)
├── ASGI loop (async)
│   ├── 12 routers (request handlers)
│   ├── WebSocket handler
│   └── Lifespan: init_schema() + start worker
│
└── JobWorker (daemon=True thread)
    ├── poll_loop() every 0.5s
    └── run_job() blocks until done
        ├── ASR (CUDA, blocks 5-30s)
        ├── Spellfix (HTTP, blocks 1-3s)
        └── ffmpeg burn (CPU, blocks 5-60s)
```

### Startup Sequence

```python
# main.py
async def lifespan(app):
    # 1. init_schema() — create tables if not exist
    # 2. recover_stale_jobs() — set running→error for jobs
    #    stuck from previous crash
    # 3. worker = JobWorker(...)
    # 4. worker.start() — daemon thread begins
    # 5. yield (serve requests)
    # 6. on shutdown: worker.stop(), worker.join(timeout=10)
```

### Concurrency Model

- **HTTP:** async (uvicorn handles 1000+ concurrent connections)
- **Worker:** 1 thread, 1 job at a time
- **DB:** 1 connection per request (SQLite) or pooled (MySQL)
- **WebSocket:** 1 connection per subscriber, in-process dict
- **ffmpeg:** 1 subprocess per burn, max 1 concurrent (`APP_FFMPEG_GLOBAL_MAX=1`)

---

## External Integrations

### M3 API (LLM)

```
┌─────────────────┐         ┌──────────────────┐
│  AutoSu Worker  │  HTTP   │  api.minimax.io  │
│                 ├────────►│                  │
│  - spellfix     │  POST   │  MiniMax-M3      │
│  - suggest-     │  JSON   │  (OpenAI-compat) │
│    templates    │◄────────┤                  │
└─────────────────┘         └──────────────────┘
```

- **Endpoint:** `https://api.minimax.io/v1/chat/completions`
- **Model:** `MiniMax-M3` (1M context, agentic reasoning)
- **API style:** OpenAI-compatible (auto-detected from model name)
- **Auth:** Bearer token from `MINIMAX_API_KEY` env var
- **Timeout:** 60s default (`AUTOSU_MINIMAX_TIMEOUT_SEC`)
- **Retry:** 3 retries on 429/5xx with exponential backoff
- **Batch:** 40 cues per request (`AUTOSU_MINIMAX_BATCH_SIZE`)

### HuggingFace (Pathumma)

```
┌─────────────────┐         ┌──────────────────┐
│  AutoSu Worker  │  HTTP   │  HuggingFace     │
│                 ├────────►│  Hub             │
│  - download     │  HTTPS  │  (nectec/        │
│    model.safetensors        │  Pathumma-...)  │
└─────────────────┘         └──────────────────┘
```

- **Used for:** initial model download (2.9 GB)
- **After:** model stored locally at `/opt/autosu-studio/models/pathumma/`
- **No runtime call** — pure local inference

### MySQL

```
┌─────────────────┐         ┌──────────────────┐
│  AutoSu App     │  TCP    │  MySQL 8.0       │
│  (PyMySQL)      ├────────►│  62.84.178.0:3306│
│                 │  SQL    │  db=autosu       │
└─────────────────┘         └──────────────────┘
```

- **Driver:** PyMySQL (synchronous, no pool)
- **Auth:** user=autosu, password from `DB_PASSWORD` env var
- **Schema:** 5 tables (users, refresh_tokens, jobs, job_events, api_tokens)
- **Auto-create:** `init_schema()` runs on startup

### ffmpeg (subprocess)

```
┌─────────────────┐         ┌──────────────────┐
│  AutoSu Worker  │  exec   │  ffmpeg 6.1      │
│                 ├────────►│  /usr/bin/ffmpeg │
│  - convert      │  args   │                  │
│  - burn         │         │  (libx264/       │
│  - probe        │         │   h264_nvenc)    │
└─────────────────┘         └──────────────────┘
```

- **Used for:** MP4 probing, audio extraction, subtitle burn
- **Concurrency:** max 1 (`APP_FFMPEG_GLOBAL_MAX=1`)
- **Timeout:** 5 min default (configurable per call)
- **Encoder chain:** libx264 → h264_nvenc → other (auto-fallback)

### GPU (CUDA)

```
┌─────────────────┐         ┌──────────────────┐
│  AutoSu Engine  │  CUDA   │  NVIDIA RTX 3050 │
│  (PyTorch/HF)   ├────────►│  6GB VRAM        │
│                 │  kernel │                  │
│  - Whisper      │         │  Driver 560+     │
│  - Pathumma     │         │  CUDA 12+        │
└─────────────────┘         └──────────────────┘
```

- **VRAM budget:** 6 GB
- **Pathumma:** 2.3 GB (fp16 safetensors)
- **Whisper large:** 10 GB (DOESN'T FIT — use Pathumma)
- **Whisper medium:** 5 GB
- **Shared with:** user's dubbing service (1.9 GB)
- **Free:** ~1.7 GB buffer

---

## Storage Layout

### On Disk

```
/opt/autosu-studio/                    # Production code
├── .env                                # 🔐 Secrets (chmod 600)
├── main.py                             # Entry point
├── app/                                # Backend (8,722 LoC)
├── static/                             # Frontend (~5,500 LoC)
├── data/                               # Runtime (gitignored)
│   ├── autosu.db                       # SQLite only (if DB_BACKEND=sqlite)
│   ├── uploads/{user_id}/{job_id}/
│   │   └── original.mp4                # Input files
│   ├── outputs/{user_id}/{job_id}/withsub/
│   │   ├── *.autosu.mp4                # Burned output
│   │   ├── *.autosu.srt                # Subtitle SRT
│   │   └── *.autosu.ass                # Subtitle ASS
│   ├── cache/                          # HF cache
│   ├── triton_cache/                   # Whisper kernel cache
│   └── user_settings.json              # Per-user settings
├── models/                             # Model weights (gitignored, 5+ GB)
│   ├── whisper/
│   │   ├── tiny.pt
│   │   ├── base.pt
│   │   ├── small.pt
│   │   ├── medium.pt
│   │   └── large-v3.pt
│   └── pathumma/
│       └── model.safetensors            # 2.9 GB
├── .venv/                              # Python 3.12 venv (gitignored)
└── logs/                               # (if enabled)

/var/www/                               # Static sites (gitignored)
├── manual/                             # /manual/ → user manual
├── proposal/                           # /proposal/ → project proposal
└── dev-reports/                        # /report/ → dev-only

/etc/systemd/system/
├── autosu-studio.service               # Production
└── autosu-studio-dev.service           # Dev

/etc/nginx/sites-enabled/
├── freesub.cutdee.com.conf             # HTTP (redirect to HTTPS)
├── freesub.cutdee.com.ssl.conf         # HTTPS + /manual/ + /proposal/
└── tt2026online-v3-dev.sj88ai.com.conf # Dev

/etc/letsencrypt/live/
├── freesub.cutdee.com/                 # SSL cert for prod
└── tt2026online-v3-dev.sj88ai.com/    # SSL cert for dev
```

### In-Memory

```
_WHISPER_MODEL_CACHE = {
    "tiny": (model, last_used),
    "base": (model, last_used),
    ...
}
_PATHUMMA_MODEL_CACHE = {
    "pathumma": (model, processor, last_used)
}
_WS_SUBSCRIBERS = {
    job_id: [asyncio.Queue(), ...]
}
```

Idle unload: `APP_WHISPER_UNLOAD_AFTER_RUN=1` (default) — unloads after each job to save VRAM.

---

## Network Architecture

### Ports

| Port | Service | Protocol | Bound to | Firewall |
|---|---|---|---|---|
| 22 | SSH | TCP | 0.0.0.0 | fail2ban |
| 80 | nginx HTTP | TCP | 0.0.0.0 | open (redirects to 443) |
| 443 | nginx HTTPS | TCP | 0.0.0.0 | open (Let's Encrypt) |
| 55501 | FastAPI (prod) | TCP | 127.0.0.1 | loopback only (via nginx) |
| 44441 | FastAPI (dev) | TCP | 127.0.0.1 | loopback only |
| 3306 | MySQL (remote) | TCP | remote: 62.84.178.0 | UFW allow from 157.85.107.40 |

### Request Flow (External)

```
User Browser (anywhere)
  ↓ HTTPS
Cloudflare (DNS proxy, DDoS protection)
  ↓ HTTPS (Cloudflare edge terminates SSL)
nginx (157.85.107.40:443, terminates SSL again)
  ↓ HTTP (loopback)
FastAPI (127.0.0.1:55501)
```

### Internal Network

```
FastAPI (127.0.0.1:55501)
  ↓ PyMySQL (TCP)
MySQL (62.84.178.0:3306) — REMOTE

FastAPI
  ↓ subprocess (local)
ffmpeg (local) + GPU (local)

FastAPI
  ↓ HTTP (internet)
M3 API (api.minimax.io:443)
```

---

## Failure Modes & Recovery

| Failure | Detection | Recovery |
|---|---|---|
| **FastAPI crash** | systemd restart | Auto-restart, worker resumes |
| **Worker stuck on bad job** | Job > 30 min without progress | `recover_stale_jobs()` on next startup marks as error |
| **MySQL down** | 502 on jobs page | Wait + retry, fallback to SQLite? (not implemented) |
| **Pathumma OOM** | Worker catches + job error | User retries with smaller model |
| **ffmpeg timeout** | Process.kill() + job error | User retries |
| **Disk full** | upload fail | Cleanup old outputs, alert user |
| **VRAM contention** | CUDA OOM | Wait for other GPU processes to free, or kill them |
| **M3 API down** | Spellfix fails, original kept | Job succeeds with raw text |
| **nginx down** | HTTPS 502 | systemd restart nginx |
| **Cert expired** | HTTPS fail | certbot renew (auto via cron) |
| **Server reboot** | Service down | systemd auto-start on boot |

---

## Design Principles

1. **Stateless services** — no in-memory state for business logic (except model cache)
2. **DB is source of truth** — workers poll DB, never keep state in memory
3. **Idempotent operations** — rerun/reburn always create new rows
4. **Fail loud, fail fast** — errors propagate as events, never silently swallowed
5. **Layered architecture** — strict dependency direction (top-down)
6. **Single concurrent job** — VRAM budget forces this
7. **Config over code** — settings.py + env vars, no hardcoded values
8. **Gitignored secrets** — `.env` never committed (see SECURITY.md)
9. **WebSocket for live UX** — polling every 1s would be wasteful
10. **Idiomatic Python** — type hints, dataclasses, async/await where applicable

---

## Related Documents

- **DATABASE.md** — Schema details, ER diagram, key queries
- **RUNBOOK.md** — Day-to-day operations
- **TROUBLESHOOTING.md** — Issue cookbook
- **CHANGELOG.md** — Version history
- **GLOSSARY.md** — Terms and acronyms
- **CONTRIBUTING.md** — Code style + PR process
- **docs/RECIPES/** — How-to guides
- **deploy/proposal/index.html** — Business proposal (22 sections)
- **deploy/manual/index.html** — User manual (20 sections)
