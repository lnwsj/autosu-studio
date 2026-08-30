# ClipForge

> **Local-first desktop tool for video → subtitle → burned MP4.** Everything runs on your machine — no cloud, no API keys, no data leaving the computer.
>
> Built with **Tauri 2** (Rust shell) + **FastAPI** sidecar (bundled via PyInstaller) + **Vite + Vanilla JS** frontend.
>
> ✅ **Verified working** — full E2E browser test passed on 2026-08-31 ([details](docs/testing.md)).

> Sits at `desktop_trae/` in the autosu-studio workspace but is fully standalone — **no files in `app/`, `static/`, `desktop/`, or `data/` of the parent project are imported, read, or written.**

---

## Table of contents

- [Features](#features)
- [Quick start](#quick-start)
- [Build (portable single .exe)](#build-portable-single-exe)
- [Usage walkthrough](#usage-walkthrough)
- [Project structure](#project-structure)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [How it differs from AutoSu Studio](#how-it-differs-from-autosu-studio-parent-project)
- [License](#license)

---

## Features

- 🎬 **Drop a video** → automatic transcription with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (local)
- 🇹🇭 **Thai-aware tokenization** via `pythainlp` `syllable_tokenize`
- ✏️ **Cue editor** — adjust start/end time and text inline, re-burn with one click
- 🔥 **Burn-in** with ffmpeg (encoder chain: `libx264` → `h264_nvenc` → `mpeg4`)
- 📤 Export **MP4 / SRT / WebVTT**
- 🌓 **Dark / light theme**
- 📡 **Real-time progress** via WebSocket
- 💾 **Portable single .exe** — no installer needed
- 🔄 **GPU/CPU auto-fallback** — uses CUDA if available, falls back to CPU int8 if CUDA DLLs are missing
- 🎯 **Preflight check** — warns about model size, file size, language mismatch before processing

---

## Quick start (development)

### Prerequisites

- Python 3.10+
- Node.js 18+
- ffmpeg in PATH (or set `CLIPFORGE_FFMPEG_PATH`)
- (Optional) CUDA toolkit for GPU acceleration

### 1. Backend

```powershell
cd backend
python -m venv ../.venv-cf
../.venv-cf/Scripts/python -m pip install -r requirements.txt
python -m clipforge_backend --port 55601
```

You should see:

```
INFO:     Uvicorn running on http://127.0.0.1:55601
```

### 2. Frontend (separate terminal)

```powershell
cd src
npm install
npm run dev
```

Open `http://127.0.0.1:5183/` — Vite proxies API calls to the backend on `:55601` automatically.

### 3. Tests

```powershell
# Unit tests (backend)
cd backend
python -m pytest tests/test_*.py -v
# Expected: 9 passed in ~1s

# E2E test (full browser flow)
python -m pip install playwright
python -m playwright install chromium
python tests/e2e_browser.py
# Expected: 9 step flow with screenshots + downloaded files
```

---

## Build (portable single .exe)

### One-shot

```powershell
# from this folder (desktop_trae/)
.\build_all.ps1
```

This runs 3 stages:

1. **Frontend** — `vite build` → `dist/`
2. **Backend sidecar** — PyInstaller → `src-tauri/binaries/clipforge-backend-x86_64-pc-windows-msvc.exe`
3. **Tauri** — `cargo tauri build --bundles nsis`

### Outputs

- `src-tauri/target/release/clipforge.exe` — single portable exe (drop anywhere, double-click)
- `src-tauri/target/release/bundle/nsis/ClipForge_0.1.0_x64-setup.exe` — optional installer

### To skip Tauri (just build the sidecar)

```powershell
.\backend\scripts\build_sidecar.ps1
```

See [docs/build.md](docs/build.md) for the full step-by-step build process.

---

## Usage walkthrough

1. **Launch ClipForge** — the Tauri window opens at `http://127.0.0.1:55601`
2. **Drop a video** onto the dropzone (or click "browse")
3. **Configure** — pick Whisper model (tiny/base/small/medium/large-v3), language (Thai/English/Japanese/...), and whether to burn subtitles
4. **Wait for transcribe** — real-time progress bar shows stage, ETA, and log
5. **Edit cues** — adjust start/end time and text inline, click "Re-burn" to render changes
6. **Export** — download MP4 (burned), SRT, or WebVTT

![Landing](test-output/01_landing.png)
![Edit cues](test-output/04_edit.png)
![Export](test-output/06_export.png)

---

## Project structure

```
desktop_trae/
├── PLAN_desktop_trae.md       # full design doc (verified status)
├── README.md                  # this file
├── CHANGELOG.md               # development log + bugfixes
├── build_all.ps1              # one-shot build
├── .gitignore
│
├── backend/                   # FastAPI sidecar (isolated, standalone)
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── clipforge_backend/
│   │   ├── __init__.py
│   │   ├── __main__.py        # python -m clipforge_backend
│   │   ├── app.py             # FastAPI factory
│   │   ├── config.py          # settings (env-driven, CLIPFORGE_* prefix)
│   │   ├── routes/
│   │   │   ├── system.py      # /healthz, /runtime
│   │   │   ├── jobs.py        # POST/GET/DELETE /jobs
│   │   │   ├── subtitles.py   # GET/PUT /jobs/{id}/cues
│   │   │   ├── exports.py     # GET /jobs/{id}/export/{srt|vtt|mp4}
│   │   │   └── ws.py          # WebSocket /ws/jobs/{id}
│   │   ├── core/
│   │   │   ├── jobs_store.py  # in-memory job registry + WS broadcaster
│   │   │   ├── probe.py       # ffprobe wrapper
│   │   │   ├── transcribe.py  # faster-whisper + GPU/CPU fallback
│   │   │   ├── tokens.py      # pythainlp syllable_tokenize
│   │   │   ├── burn.py        # ffmpeg burn with encoder chain + Win path workaround
│   │   │   ├── runner.py      # probe → audio extract → transcribe → burn
│   │   │   └── srt.py         # SRT/VTT serializers
│   │   └── templates/burn.ass # default subtitle style (own asset)
│   ├── tests/
│   │   ├── test_smoke.py      # 3 tests
│   │   ├── test_srt.py        # 3 tests
│   │   ├── test_tokens.py     # 3 tests
│   │   └── e2e_browser.py     # Playwright headless E2E
│   └── scripts/
│       ├── build_sidecar.ps1  # PyInstaller → src-tauri/binaries/
│       └── dev.ps1
│
├── src/                       # Vite + Vanilla JS frontend
│   ├── package.json
│   ├── vite.config.js         # proxy /jobs /healthz /runtime /ws → :55601
│   ├── index.html
│   ├── main.js                # UI controller
│   ├── api.js                 # fetch + WebSocket client
│   ├── style.css
│   ├── ui/
│   │   ├── cueEditor.js       # cue table editor
│   │   └── toasts.js
│   └── assets/logo.svg
│
├── src-tauri/                 # Rust shell (Tauri 2)
│   ├── Cargo.toml
│   ├── tauri.conf.json
│   ├── build.rs
│   ├── capabilities/default.json
│   ├── icons/README.md
│   ├── binaries/              # sidecar .exe lives here after build
│   └── src/
│       ├── main.rs
│       ├── lib.rs             # spawn sidecar + window lifecycle + IPC
│       └── port.rs            # free-port discovery + healthcheck
│
├── dist/                      # vite build output → Tauri frontendDist
├── docs/
│   ├── architecture.md
│   ├── api.md                 # all endpoints with request/response examples
│   ├── build.md               # step-by-step portable build
│   ├── testing.md             # E2E test details + screenshots
│   └── troubleshooting.md     # known issues + fixes
│
└── test-output/               # E2E artifacts (gitignored)
    ├── 01_landing.png … 06_export.png
    ├── downloaded.mp4 / .srt / .vtt
    └── e2e_log*.txt
```

---

## Configuration

All env vars are prefixed `CLIPFORGE_`:

| Var | Default | Purpose |
|---|---|---|
| `CLIPFORGE_HOST` | `127.0.0.1` | Bind host |
| `CLIPFORGE_PORT` | `55601` | Bind port (different from AutoSu Studio's 55501) |
| `CLIPFORGE_DATA_DIR` | `%LOCALAPPDATA%\ClipForge` | Persistent data |
| `CLIPFORGE_FFMPEG_PATH` | auto-detect | ffmpeg binary |
| `CLIPFORGE_FFPROBE_PATH` | auto-detect | ffprobe binary |
| `CLIPFORGE_WHISPER_MODEL` | `small` | tiny / base / small / medium / large-v3 |
| `CLIPFORGE_WHISPER_COMPUTE_TYPE` | `auto` | auto / int8 / float16 / float32 |
| `CLIPFORGE_WHISPER_MODELS_DIR` | `<data>/models` | Whisper model cache |
| `CLIPFORGE_MAX_UPLOAD_MB` | `2048` | Upload limit |
| `CLIPFORGE_CORS_ORIGINS` | `http://127.0.0.1:55601` | Comma-separated CORS origins |

---

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full architecture diagram.

**Three-layer model:**

1. **Tauri WebView2** (Chromium) — renders the UI
2. **FastAPI sidecar** (uvicorn on 127.0.0.1:55601) — handles jobs
3. **ffmpeg / ffprobe** (system binaries) — audio extraction + burn

**Job lifecycle:**

```
queued → probing → extracting_audio → transcribing → ready
                                                   ↓
                                       (edit cues) → re_burning → done
                                                   ↓
                                                burning → done
```

State changes are pushed to the frontend via WebSocket (`/ws/jobs/{id}`).

---

## Testing

See [docs/testing.md](docs/testing.md).

**Unit tests (9 tests):**
```powershell
cd backend
python -m pytest tests/test_*.py -v
```

**E2E browser test:**
```powershell
python tests/e2e_browser.py
```

This launches a headless Chromium, drops a real video file, runs the full UI flow, downloads all exports, and asserts:
- No console errors
- No network errors (4xx/5xx)
- 2 cues are transcribed from the test video
- MP4 download succeeds
- SRT + VTT downloads succeed

Verified output: `test-output/01_landing.png` → `06_export.png`, `downloaded.mp4`, `.srt`, `.vtt`.

---

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md) for known issues + fixes.

Common ones:

| Problem | Fix |
|---|---|
| `cublas64_12.dll is not found` | Already auto-fixed: engine falls back to CPU int8. To use GPU, install CUDA toolkit + cuBLAS. |
| `ass=` filter error on Windows | Already auto-fixed: ASS is written to the output dir, passed with bare filename, ffmpeg runs with cwd=output_dir. |
| `404 on /jobs/{id}/export/srt` | Already auto-fixed: routes for exports are registered before `/jobs/{job_id}` to avoid shadowing. |
| CORS error in dev | Use Vite proxy (`/jobs`, `/healthz`, etc.) — frontend uses relative URLs in dev. |
| Whisper model slow on first run | First run downloads ~75 MB (tiny) to ~1.5 GB (small). Cached at `%LOCALAPPDATA%\ClipForge\models\`. |
| Backend not reachable from Tauri | Tauri shell discovers free port starting at 55601 — if 55601-55700 is taken, picks the next free one. |

---

## How it differs from AutoSu Studio (parent project)

| | AutoSu Studio | ClipForge |
|---|---|---|
| **Purpose** | Multi-user web service | Local desktop tool |
| **Auth** | JWT, accounts, approval | None (single user) |
| **DB** | SQLite/MySQL | None (in-memory) |
| **Templates** | 21 styles | 1 default ASS |
| **Spellfix** | M3 LLM (cloud) | None (local-only) |
| **ASR backend** | faster-whisper + Pathumma | faster-whisper |
| **Network** | API + browser frontend | localhost only |
| **Distribution** | systemd service | portable .exe |
| **Port** | 55501 | 55601 |
| **Data dir** | `<project>/data` | `%LOCALAPPDATA%\ClipForge` |

**Zero file/code overlap.** Both projects can run side-by-side without interfering.

---

## Development tips

- **First run downloads a Whisper model** (~75 MB for `tiny`, ~1.5 GB for `small`). Models are cached at `%LOCALAPPDATA%\ClipForge\models\`.
- **GPU acceleration** is automatic if PyTorch + CUDA is available; otherwise CPU int8 is used.
- To reset all data: delete `%LOCALAPPDATA%\ClipForge\`.
- Tauri dev shell: `cd src-tauri && cargo tauri dev`.
- View API docs at `http://127.0.0.1:55601/api/docs` when backend is running.

---

## License

Private — © ClipForge
