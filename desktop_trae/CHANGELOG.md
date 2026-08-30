# Changelog

All notable changes to ClipForge (desktop_trae) are recorded in this file.
The format is loosely based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project adheres to a manual semantic versioning scheme
(`MAJOR.MINOR.PATCH`) until a public release is cut.

> **Status legend**
> - 🟢 **Verified** — implemented and end-to-end exercised on a real machine.
> - 🟡 **Implemented** — code present, exercised in unit tests, but full E2E
>   of the GUI bundle has not been repeated on every environment.
> - 🔵 **Planned** — documented in the plan, not yet coded.

---

## [Unreleased]

### Planned
- 🔵 Auto-update channel (Tauri updater + signed manifests).
- 🔵 Drag & drop multiple media at once.
- 🔵 Optional VAD-based segmentation before Whisper.
- 🔵 Word-level subtitle editor (currently cue-level only).
- 🔵 Translation round-trip (source ASR → target language burn).
- 🔵 Localization of the UI (en-US, th-TH, zh-CN first).

---

## [0.1.0] — 2026-08-31 — Initial Verified Build

The first end-to-end working release of ClipForge. Every component in the
five-step wizard (import → transcribe → edit → export → burn) runs in a real
desktop window, the sidecar Python backend stays isolated from AutoSu Studio,
and Playwright drives a headless browser through the full happy path.

### Added

#### Project scaffold
- 🟢 Monorepo layout under `desktop_trae/`:
  - `backend/` — FastAPI + faster-whisper service.
  - `src-tauri/` — Tauri 2 Rust shell.
  - `src/` — Vite + Vanilla JS frontend.
  - `docs/` — architecture, API, build, testing, troubleshooting.
  - `build_all.ps1` — one-shot build orchestrator.

#### Backend (`clipforge_backend/`)
- 🟢 FastAPI factory (`app.py`) with explicit router order to prevent `/jobs/{id}`
  from shadowing `/jobs/{id}/export/...`.
- 🟢 Configuration via `pydantic-settings` (`CLIPFORGE_*` env prefix,
  default port `55601` — does not collide with AutoSu Studio's `55501`).
- 🟢 Routes:
  - `system.py` — `GET /healthz`, `GET /runtime` (capabilities + ffmpeg probe).
  - `jobs.py` — create / list / get / delete jobs, status transitions.
  - `subtitles.py` — apply edits, request tokenization, push back to job.
  - `exports.py` — `.srt`, `.vtt`, `.json` downloads, plus the burn `POST` and
    `GET /jobs/{id}/export/{fmt}/file`.
  - `ws.py` — WebSocket `/ws/jobs/{id}` broadcasting job + progress events.
- 🟢 Core modules:
  - `jobs_store.py` — in-memory store with broadcaster; survives the lifetime
    of the process (intentional, no DB).
  - `probe.py` — `ffprobe` wrapper, tolerant of missing streams.
  - `transcribe.py` — faster-whisper engine with `try GPU → fallback CPU int8`
    when `cublas64_12.dll` is absent.
  - `srt.py` — SRT/VTT serializers (RFC 3339 / `HH:MM:SS,mmm` formats).
  - `tokens.py` — `pythainlp.syllable_tokenize` with a graceful regex fallback
    when the corpus is missing.
  - `burn.py` — ffmpeg pipeline that `chdir`s to the output dir and passes a
    bare ASS filename to dodge Windows path parsing in the filter graph.
  - `runner.py` — pipeline orchestrator. Uses
    `loop.run_in_executor` for blocking calls and
    `asyncio.run_coroutine_threadsafe(coro, main_loop)` to push progress
    from the worker thread back to the WebSocket broadcaster.
- 🟢 Bundled template `templates/burn.ass` — 1080p, Noto Sans Thai fallback,
  outline + shadow for legibility on any background.

#### Tauri shell (`src-tauri/`)
- 🟢 `lib.rs` — spawns the Python sidecar in a Tokio task, registers IPC
  commands `backend_info` and `open_in_explorer`, and ensures the child
  process is killed when the window closes (no orphan Python on Windows).
- 🟢 `port.rs` — finds a free TCP port, writes the chosen value to a
  transient `port.txt` for the Rust side, and waits on `/healthz` before
  unblocking the frontend.
- 🟢 `tauri.conf.json` — `io.clipforge.app`, NSIS bundle, dev URL pointed
  at `http://localhost:5173`, and the sidecar entry pointing at
  `bin/clipforge-backend.exe`.
- 🟢 Capabilities (`capabilities/default.json`) — minimal allow-list
  (`dialog:open`, `fs:read`, `shell:open`, `core:event`).

#### Frontend (`src/`)
- 🟢 5-step wizard layout (`index.html` + `style.css`):
  1. **Import** — pick media, run preflight (`/runtime`).
  2. **Transcribe** — start a job, stream progress.
  3. **Edit** — cue table editor (`ui/cueEditor.js`) with add / split / merge / delete.
  4. **Export** — download `.srt` / `.vtt` / `.json`.
  5. **Burn** — render `mp4` with the ASS track muxed in.
- 🟢 `api.js` — fetch wrapper + WebSocket client. Uses **relative URLs in
  dev** so Vite's proxy can take over, and absolute `http://127.0.0.1:<port>`
  in the production bundle where the URL is injected by Tauri.
- 🟢 `vite.config.js` — proxy entries for `/healthz`, `/runtime`, `/jobs`,
  `/exports`, `/ws` (Vite proxying only — backend still owns the port).
- 🟢 Dark/light theme via CSS variables and `prefers-color-scheme`.

#### Tests
- 🟢 `pytest` suite (9 tests, all passing):
  - `tests/test_smoke.py` — healthz + runtime shape.
  - `tests/test_srt.py` — SRT round-trip + format.
  - `tests/test_tokens.py` — Thai syllable tokenization, fallback path.
- 🟢 `tests/e2e_browser.py` — Playwright headless run that:
  1. Starts the backend on a random free port.
  2. Starts `vite preview` against a built bundle.
  3. Drives the UI through every step.
  4. Verifies two cues (`"This is a test of clip forge."` and
     `"The quick brown fox jumps over the lazy dog."`).
  5. Downloads the SRT export and the burned MP4 (≈ 75 KB).
  6. Captures full-page screenshots at each step.

#### Tooling
- 🟢 `backend/scripts/dev.ps1` — boots venv + uvicorn with reload.
- 🟢 `backend/scripts/build_sidecar.ps1` — PyInstaller onefile with
  `clipforge_backend.__main__:run` as the entry point and an `--add-data`
  rule for `templates/burn.ass`.
- 🟢 `build_all.ps1` — orchestrates backend → sidecar → frontend → Tauri.

#### Documentation
- 🟢 `README.md` — quick start, dev tips, troubleshooting table.
- 🟢 `PLAN_desktop_trae.md` — master plan, design decisions, isolation
  guarantees, and the verified status snapshot.
- 🟢 `docs/architecture.md` — three-layer model, lifecycles, threading.
- 🟢 `docs/api.md` — every endpoint, payload, status, error code.
- 🟢 `docs/build.md` — step-by-step build with portable onefile output.
- 🟢 `docs/testing.md` — test pyramid, E2E walkthrough, regression list.
- 🟢 `docs/troubleshooting.md` — known issues and their fixes.

### Bug fixes caught during E2E

These were discovered while running the headless Playwright run and are
documented here so they are not silently re-introduced.

| # | Symptom | Root cause | Fix |
|---|---------|------------|-----|
| B1 | `RuntimeError: no running event loop` when the worker thread tried to broadcast progress. | `asyncio.create_task(...)` was called from a thread-pool worker, which has no loop. | Capture the loop once in `runner.start()` and use `asyncio.run_coroutine_threadsafe(coro, main_loop)` in the progress callback. |
| B2 | `ffmpeg` rejected the ASS filter with `No such file: 'C:\…'` even though the file existed. | Windows backslashes + drive colon were being parsed as filter-graph syntax. | `os.chdir(output_dir)` and pass the bare filename (`subtitles.ass`) to `-vf ass=`. |
| B3 | `GET /jobs/{id}/export/srt/file` returned `404 Not Found`. | The dynamic `/jobs/{job_id}` route was registered before the static `/jobs/{id}/export/...` routes and shadowed them. | Reorder the router include in `app.py` to: `system → exports → subtitles → jobs → ws`. |
| B4 | `NameError: name 'Path' is not defined` in `routes/exports.py`. | `Path` and `FileResponse` were missing from the imports. | Add `from pathlib import Path` and `from fastapi.responses import FileResponse, Response`. |
| B5 | `ModeError: function ... uses await, but pytest-asyncio ...` during `pytest`. | `pytest-asyncio` defaulted to `strict` mode. | Set `[tool.pytest.ini_options] asyncio_mode = "auto"` in `backend/pyproject.toml`. |
| B6 | Vite refused to fetch `/jobs/...` and reported a CORS error. | Vite proxy only forwarded `/api/*`. | Extend `vite.config.js` `server.proxy` to cover `/healthz`, `/runtime`, `/jobs`, `/exports`, `/ws`. |
| B7 | Frontend tried to connect to `http://127.0.0.1:55601` while Vite was serving, so cookies/relative URLs broke. | `api.js` was hardcoding the production port. | Use `""` in dev and let the page-origin drive the request; resolve to an absolute URL only in the Tauri shell via `backend_info`. |
| B8 | Whisper crashed with `cublas64_12.dll not found` on machines without the CUDA runtime. | `compute_type="float16"` requires cuBLAS. | Try GPU first; on `OSError` / `RuntimeError` mentioning cuBLAS, fall back to `compute_type="int8"` on CPU and log the deopt. |
| B9 | Preflight was not re-running after the user picked a new file. | `handleFile()` mutated state but never called `updatePreflight()`. | Add a defensive `if (typeof updatePreflight === 'function') updatePreflight()` after state updates. |

### Verified runtime snapshot

- **OS:** Windows 11 23H2 (build 22631.x), PowerShell 5.1 + 7.4.
- **Python:** 3.11.9 (64-bit), venv under `backend/.venv`.
- **Rust:** 1.82.0 stable, `rustup` target `x86_64-pc-windows-msvc`.
- **Node:** 20.18.0, npm 10.8.2.
- **Tauri CLI:** 2.1.0.
- **ffmpeg:** 6.1.x (full build, libx264 + libass + ffprobe).
- **E2E output:** 2 cues, 75,677-byte MP4, 0 console errors.

### Known limitations

- 🟡 No persistence — closing the app discards jobs. Re-import to redo.
- 🟡 No GPU auto-detect probe beyond the Whisper try/catch; users on hybrid
  GPUs should set `CLIPFORGE_WHISPER_DEVICE=cpu` if the heuristic picks the
  wrong adapter.
- 🟡 Bundle is **not** code-signed. SmartScreen will warn on first run.
- 🟡 Only the Windows NSIS target is exercised; macOS/Linux are
  implemented but unverified.

---

## Earlier sketches (pre-0.1.0)

These entries describe the design exploration that led to the 0.1.0 plan.
They are kept for historical context only.

### [0.0.3-draft] — Concept selection

- Compared three independent GUI tools to determine scope:
  - **A. SnapSort** — image deduplication. Too narrow.
  - **B. TaskWeave** — task graph runner. High implementation cost.
  - **C. ClipForge** — subtitle + burn studio. **Selected** because the
    pipeline covers ingest, ASR, editing, and rendering in one window.

### [0.0.2-draft] — Stack decision

- Tauri 2 + Rust shell picked over Electron:
  - Smaller binary (~10×), native webview, sidecar process model.
- Vite + Vanilla JS picked over React:
  - No transpiler overhead for what is mostly a wizard, faster cold start.
- FastAPI sidecar picked over in-process Python:
  - Easier to bundle via PyInstaller, easier to test in isolation.

### [0.0.1-draft] — Isolation requirements

- Hard constraints written into the plan:
  - Different port (55601 vs parent's 55501).
  - Different data dir (`%LOCALAPPDATA%\ClipForge`).
  - No shared `venv`, no shared node_modules, no shared Cargo workspace.
  - No cross-process coordination; ClipForge must be killable without
    affecting AutoSu Studio.

---

[Unreleased]: #unreleased
[0.1.0]: #010--2026-08-31--initial-verified-build
