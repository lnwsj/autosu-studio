# Troubleshooting

This document collects the issues that have actually been seen while running
ClipForge on a real machine, plus a few environment-level hazards that are
worth checking before you file a bug. Each entry has:

- **Symptom** — what the user sees.
- **Likely cause** — the most common root cause.
- **Fix** — the smallest reliable resolution.
- **Verify** — how to confirm the fix worked.

If the entry you hit is not here, the next two places to look are:

1. The [CHANGELOG](../CHANGELOG.md) — every fix that landed during the
   0.1.0 E2E round is documented there with a B# tag.
2. The GitHub Issues tab of your fork (or the upstream mirror).

---

## Table of contents

- [Install / setup](#install--setup)
- [Backend boot](#backend-boot)
- [Whisper / ASR](#whisper--asr)
- [Subtitle rendering](#subtitle-rendering)
- [Burn / ffmpeg](#burn--ffmpeg)
- [Tauri shell](#tauri-shell)
- [Frontend / Vite](#frontend--vite)
- [WebSocket / progress](#websocket--progress)
- [Performance](#performance)
- [Isolation from AutoSu Studio](#isolation-from-autosu-studio)
- [Logs and debugging](#logs-and-debugging)

---

## Install / setup

### `python -m venv .venv` fails with `ensurepip is not available`

- **Symptom:** `The virtual environment was not created successfully because ensurepip is not available.`
- **Cause:** On Debian/Ubuntu, `python3-venv` is not installed. On Windows,
  the Microsoft Store stub is on PATH and points at a stripped Python.
- **Fix (Windows):** install Python 3.11+ from python.org and tick
  *Add Python to PATH*. Reopen the terminal.
- **Fix (Debian/Ubuntu):** `sudo apt install python3-venv python3.11-venv`.
- **Verify:** `python -m venv .venv && .\.venv\Scripts\Activate.ps1` succeeds.

### `pip install -r requirements.txt` fails on `tokenizers` or `onnxruntime`

- **Symptom:** `Building wheel for tokenizers (pyproject.toml) did not run successfully.`
- **Cause:** Missing MSVC build tools (Windows) or `python3-dev` (Linux).
- **Fix (Windows):** install *Build Tools for Visual Studio* with the
  *Desktop development with C++* workload, then retry.
- **Fix (Linux):** `sudo apt install build-essential python3-dev`.
- **Verify:** `pip show tokenizers` shows a version, not `WARNING: ...`.

### `npm install` fails behind a corporate proxy

- **Symptom:** `ECONNRESET` or `ETIMEDOUT` while fetching `@tauri-apps/cli`.
- **Fix:** `npm config set proxy http://<proxy>` and `npm config set https-proxy http://<proxy>`.
  If the proxy uses a self-signed cert, also set
  `npm config set strict-ssl false` (and revert it after the install).
- **Verify:** `npm install` completes with no `npm ERR!` lines.

---

## Backend boot

### `OSError: [Errno 98] Address already in use` on port 55601

- **Symptom:** `uvicorn` exits with `bind: address already in use`.
- **Cause:** Another ClipForge instance is still running, or AutoSu Studio
  on the same machine is using 55601 (rare; default for AutoSu is 55501).
- **Fix:** find the offender and stop it.
  ```powershell
  Get-NetTCPConnection -LocalPort 55601 | Select-Object OwningProcess,State
  Stop-Process -Id <pid> -Force
  ```
- **Verify:** `curl http://127.0.0.1:55601/healthz` returns `{"ok": true}`.

### `RuntimeError: no running event loop` from the worker thread

- **Symptom:** The first transcribe job crashes immediately; the
  `/healthz` endpoint still answers.
- **Cause:** Someone called `asyncio.create_task(...)` from a
  thread-pool worker (which has no loop). This is fix B1 in CHANGELOG.
- **Fix:** in `core/runner.py`, capture `loop = asyncio.get_running_loop()`
  once, then use `loop.call_soon_threadsafe(...)` or
  `asyncio.run_coroutine_threadsafe(coro, loop)` for any broadcast.
- **Verify:** start a job; the WebSocket emits at least one `progress`
  event before the worker finishes.

### `ImportError: cannot import name 'Path' from 'pathlib'`

- **Symptom:** `routes/exports.py` fails on first request.
- **Cause:** `Path` was not imported. Fix B4 in CHANGELOG.
- **Fix:** add `from pathlib import Path` and the
  `from fastapi.responses import FileResponse, Response` lines to
  `routes/exports.py`.
- **Verify:** `GET /jobs/<id>/export/srt/file` returns `200` with
  `Content-Type: application/x-subrip`.

---

## Whisper / ASR

### `cublas64_12.dll not found`

- **Symptom:** `OSError: cublas64_12.dll not found` on first transcribe.
- **Cause:** `faster-whisper` was asked for `float16` but the machine
  does not have the matching cuBLAS runtime. Fix B8 in CHANGELOG.
- **Fix:** the engine already auto-falls-back. Confirm the log line:
  ```
  [whisper] GPU init failed, falling back to CPU int8
  ```
  If you want to force CPU:
  ```powershell
  $env:CLIPFORGE_WHISPER_DEVICE = "cpu"
  ```
- **Verify:** a short clip transcribes in a few seconds (CPU) rather than
  failing outright.

### `RuntimeError: CUDA error: out of memory`

- **Symptom:** Whisper aborts on long videos or large `large-v3` models.
- **Cause:** the GPU cannot hold the chosen model + the audio chunk.
- **Fix:** lower the model and/or the beam size.
  ```powershell
  $env:CLIPFORGE_WHISPER_MODEL   = "medium"
  $env:CLIPFORGE_WHISPER_BEAM    = "1"
  $env:CLIPFORGE_WHISPER_COMPUTE = "int8"
  ```
- **Verify:** the same clip transcribes without OOM.

### Thai subtitles come back as one giant line

- **Symptom:** Cues are emitted but each `text` is the whole sentence.
- **Cause:** `pythainlp` corpus for syllable tokenization is missing, and
  the regex fallback was disabled.
- **Fix:** `pip install pythainlp` then `python -c "import pythainlp; pythainlp.corpus.download()"`
  to populate the corpus. The engine will still work without it, but with
  the regex fallback (slightly less natural breaks).
- **Verify:** `pytest backend/tests/test_tokens.py -v` passes; long Thai
  cues are now split on visible word boundaries.

### Transcription is slow on CPU

- **Symptom:** 1× realtime on a 10-minute 1080p video feels glacial.
- **Cause:** CPU `int8` is the only available compute path; `large-v3`
  is overkill for most content.
- **Fix:** drop to `small` or `medium`. If you have an NVIDIA GPU and the
  full CUDA toolkit, leave `device` on `auto` to use the GPU branch.
- **Verify:** `settings.runtime.whisper.device` shows `cuda` in `/runtime`.

---

## Subtitle rendering

### SRT shows `\r\n` when opened in Notepad

- **Symptom:** the file looks correct in VS Code but the BOM / line ending
  looks off in older editors.
- **Cause:** SRT spec uses CRLF; this is intentional.
- **Fix:** none. If your downstream tool chokes, run
  `(Get-Content file.srt -Raw) -replace "`r`n","`n" | Set-Content -NoNewline file.srt`.
- **Verify:** open in VLC — the timing should still align.

### VTT export skips the `WEBVTT` header

- **Symptom:** browsers refuse to load the file as a track.
- **Cause:** the serializer emitted `vtt` without the magic line.
- **Fix:** ensure `routes/exports.py` calls `srt.to_vtt(cues, header=True)`,
  which prepends `WEBVTT - ClipForge export`.
- **Verify:** `head -n 1 export.vtt` prints `WEBVTT - ClipForge export`.

### Edit operations return `409 Conflict`

- **Symptom:** `PUT /jobs/{id}/cues` returns 409 after a job completes.
- **Cause:** the job is in a terminal state (`done` or `error`) and edits
  are no longer accepted by design.
- **Fix:** re-import the media and start a new job. To bulk-edit a
  completed job, request an `undo` (Planned) or call
  `POST /jobs/{id}/reset` (Planned).
- **Verify:** the new job's status is `pending` and edits succeed.

---

## Burn / ffmpeg

### `ffmpeg: No such file: 'C:\…\subtitles.ass'`

- **Symptom:** the burn step fails even though the file exists.
- **Cause:** Windows path with backslashes + drive colon is being parsed
  as a filter-graph token. Fix B2 in CHANGELOG.
- **Fix:** `core/burn.py` already does `os.chdir(output_dir)` and passes
  the bare filename. If you hand-wrote a custom command, mirror that
  pattern.
- **Verify:** the MP4 plays in VLC and the captions are visible.

### `Unknown encoder 'libx264'`

- **Symptom:** `ffmpeg` exits with `Encoder not found`.
- **Cause:** the bundled `ffmpeg` was a `shared` build without `libx264`.
- **Fix:** replace it with the *full* BtbN or gyan.dev build, or run
  `choco install ffmpeg-full` to upgrade.
- **Verify:** `ffmpeg -encoders | Select-String libx264` shows the line.

### MP4 plays but captions are out of sync

- **Symptom:** text appears ~500 ms before or after the speech.
- **Cause:** `start` / `end` were edited manually without preserving the
  monotonic order. The SRT export keeps the order, but the burned ASS
  uses the timestamps as authored.
- **Fix:** in the editor, sort by `start`, then drag cues so they do not
  overlap. Re-render.
- **Verify:** VLC's subtitle delay slider can be set to `0`.

### `Permission denied` writing the MP4

- **Symptom:** `ffmpeg` exits with `Permission denied` on the output path.
- **Cause:** the destination is open in another app (VLC, Explorer preview).
- **Fix:** close the player, or write to a brand-new folder. ClipForge
  lets you pick the output directory in the Burn step.
- **Verify:** the burn completes and the file appears in the folder.

---

## Tauri shell

### `clipforge-backend.exe` is not found by the shell

- **Symptom:** the Tauri window opens, then immediately shows a connection
  error and the spinner keeps spinning.
- **Cause:** the sidecar binary is not in `src-tauri/bin/` or the
  `tauri.conf.json` `bundle.externalBin` is mis-pointed.
- **Fix:**
  1. Run `backend/scripts/build_sidecar.ps1` to produce the `.exe`.
  2. Copy it to `src-tauri/bin/clipforge-backend-x86_64-pc-windows-msvc.exe`.
  3. `npm run tauri dev` again.
- **Verify:** the devtools console shows
  `[tauri] backend ready at http://127.0.0.1:<port>`.

### Orphan `clipforge-backend.exe` after closing the window

- **Symptom:** `Get-Process clipforge-backend` shows the process is
  still running after the GUI is closed.
- **Cause:** older `lib.rs` did not register a `Drop` handler for the child.
- **Fix:** confirm `lib.rs` keeps the `Child` handle in a `tauri::State`
  and kills it in the `on_window_event` close handler.
- **Verify:** close the window, wait 2 s, the process is gone.

### `WebView2` is missing on first run

- **Symptom:** a Windows dialog says
  *“This app requires WebView2 Runtime”*.
- **Fix:** install the Evergreen Bootstrapper from Microsoft
  (`MicrosoftEdgeWebview2Setup.exe`). ClipForge does not bundle WebView2
  to keep the installer small.
- **Verify:** the installer finishes and the app launches normally.

---

## Frontend / Vite

### `vite` reports `ECONNREFUSED 127.0.0.1:55601` in dev

- **Symptom:** network panel shows the call failing while the backend
  *is* running.
- **Cause:** Vite proxy is missing the path. Fix B6 in CHANGELOG.
- **Fix:** `vite.config.js` `server.proxy` must include
  ```js
  proxy: {
    '/healthz':  'http://127.0.0.1:55601',
    '/runtime':   'http://127.0.0.1:55601',
    '/jobs':      'http://127.0.0.1:55601',
    '/exports':   'http://127.0.0.1:55601',
    '/ws':        { target: 'ws://127.0.0.1:55601', ws: true },
  }
  ```
- **Verify:** `curl http://localhost:5173/healthz` (through Vite) succeeds.

### Hard refresh does not pick up my CSS change

- **Symptom:** a `style.css` edit is not visible.
- **Cause:** the HMR socket dropped while the backend was restarting.
- **Fix:** stop `npm run dev`, restart it, hard refresh (Ctrl+Shift+R).
- **Verify:** the new class is applied.

### The wizard freezes on the *Transcribe* step

- **Symptom:** progress bar stuck at 0 %; no WebSocket frames.
- **Cause:** the WebSocket URL is `wss://` on a `http://` page, or vice
  versa. Fix B7 in CHANGELOG.
- **Fix:** `api.js` should compute the scheme from
  `window.location.protocol` and only force `ws://127.0.0.1:<port>` when
  inside Tauri (where the bundle has no origin).
- **Verify:** devtools → Network → WS shows frames flowing.

---

## WebSocket / progress

### `WebSocket disconnected: code 1006`

- **Symptom:** the connection dies immediately.
- **Cause:** the backend closed the socket because the job ID does not
  exist, or the URL has a trailing slash.
- **Fix:** confirm the job ID is correct and the URL is
  `ws://127.0.0.1:55601/ws/jobs/<id>` (no trailing slash).
- **Verify:** the same URL from `wscat` echoes the `hello` frame.

### Progress jumps from 0 % to 100 % with no intermediate frames

- **Symptom:** UI flashes from *transcribing* to *done*.
- **Cause:** the worker is running on a tiny model and finishes before the
  next 100 ms tick.
- **Fix:** none required — this is expected for short clips. For longer
  ones, drop the model to `tiny.en` and add a manual
  `await asyncio.sleep(0)` between chunks.
- **Verify:** a 5-minute clip shows a smooth progress curve.

---

## Performance

### Cold start is ~6 s on a 4-year-old laptop

- **Cause:** `faster-whisper` loads `ctranslate2` and the tokenizer on first
  call. There is no persistent cache between launches.
- **Fix:** keep the model loaded for the lifetime of the process — which
  ClipForge already does in `transcribe.WhisperEngine`. If you close and
  reopen, the second run is faster.
- **Verify:** the second job in the same session starts in < 1 s.

### Burn is GPU-accelerated but the video is still 2× realtime

- **Cause:** libx264 CPU encode, or the wrong `-preset`.
- **Fix:** in `core/burn.py` the encoder chain already prefers
  `h264_nvenc` when available. If you have a real NVENC GPU, confirm
  `ffmpeg -encoders | Select-String nvenc` is non-empty; otherwise stay
  on `libx264 -preset veryfast`.
- **Verify:** `ffprobe` of the output shows the encoder used.

---

## Isolation from AutoSu Studio

### Both apps want port 55601

- **Symptom:** only the first to launch succeeds.
- **Cause:** the user changed `CLIPFORGE_PORT` to match AutoSu Studio.
- **Fix:** keep `CLIPFORGE_PORT` at the default `55601` and AutoSu Studio
  at `55501`. If you need to override, pick a port that is otherwise
  unused on the box.
- **Verify:** `Test-NetConnection -ComputerName 127.0.0.1 -Port 55601`
  shows `TcpTestSucceeded : True` only when ClipForge is running.

### ClipForge wrote to `~/Documents/AutoSu/...`

- **Symptom:** data appears under the parent's data dir.
- **Cause:** someone overrode `CLIPFORGE_DATA_DIR` to point there.
- **Fix:** unset the env var. The default is
  `%LOCALAPPDATA%\ClipForge\` (Windows) or
  `$XDG_DATA_HOME/clipforge/` (Linux).
- **Verify:** `Get-ChildItem $env:LOCALAPPDATA\ClipForge` lists the
  expected outputs and nothing else.

### A change to `desktop_trae` broke AutoSu Studio

- **Symptom:** parent project no longer boots.
- **Cause:** unlikely — `desktop_trae/` is an isolated monorepo with its
  own `venv`, `node_modules`, `Cargo.toml`, and data dir. If this ever
  happens, the most likely culprit is a shared toolchain (e.g. a global
  `pip` install via `pip install --user`).
- **Fix:** keep every dependency install *inside* the project; never use
  `--user` or `sudo pip install`. If the parent breaks, re-validate with
  the original `autosu-studio` install script first.
- **Verify:** `desktop_trae/.venv` and the parent `venv` resolve to
  different `sys.prefix` values.

---

## Logs and debugging

### Where are the backend logs?

- **dev (Vite + uvicorn):** stdout in the terminal that ran
  `backend/scripts/dev.ps1`.
- **Tauri dev:** the Tauri console (the same window that has the Rust
  panic button) plus `~/.clipforge/clipforge.log` if you enabled file
  logging in `config.py`.
- **Production:** `%LOCALAPPDATA%\ClipForge\logs\clipforge-YYYYMMDD.log`
  is rotated daily. The most recent file is symlinked to `clipforge.log`.

### How do I enable verbose logging?

```powershell
$env:CLIPFORGE_LOG_LEVEL = "DEBUG"
npm run tauri dev
```

This surfaces per-cue ASR events, per-frame ffmpeg progress, and the
WebSocket broadcaster heartbeats.

### How do I capture a minimal repro for a bug?

1. Set `CLIPFORGE_LOG_LEVEL=DEBUG`.
2. Reproduce the bug.
3. `Compress-Archive -Path $env:LOCALAPPDATA\ClipForge\logs -DestinationPath clipforge-repro.zip`.
4. Attach the zip plus the original media (or a short clip with the same
   symptoms) to the issue.

### Frontend devtools

In `npm run tauri dev` press `Ctrl+Shift+I` (Windows/Linux) or
`Cmd+Option+I` (macOS) to open the WebView devtools. The Console tab is
where the `api.js` logger and the WebSocket frames live.

---

## When nothing on this page helps

Open an issue with:

- ClipForge version (`cat CHANGELOG.md` → first heading).
- OS, Python, Node, Rust versions.
- The exact command line you ran.
- The last 200 lines of the log file.
- A short input clip (under 30 s) that triggers the bug.

Without the log file and the input clip, maintainers will usually ask for
them anyway — saving the round-trip speeds up the fix.
