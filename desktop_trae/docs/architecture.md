# ClipForge — Architecture

> Last updated: 2026-08-31 — verified by E2E test

## 1. Layer model

```
┌─────────────────────────────────────────────────────────────────────┐
│ Layer 1: Tauri WebView2 (Chromium)                                   │
│   - Loads http://127.0.0.1:55601 (after Rust shell rewrites URL)    │
│   - Renders index.html + main.js (Vite-built bundle in dist/)        │
│   - Talks to backend via fetch + WebSocket                          │
│   - IPC commands to Rust (open_in_explorer, backend_info)           │
│   - ~9 KB JS, ~7 KB CSS, ~5 KB HTML (gzipped)                        │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              │ HTTP/WS (localhost only)
                              │ fetch /healthz, /runtime, /jobs/*, /ws/jobs/*
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Layer 2: FastAPI sidecar (PyInstaller-bundled .exe)                  │
│   - uvicorn server on 127.0.0.1:55601                               │
│   - In-memory JobsStore (no DB) — keyed by uuid.hex[:12]            │
│   - JobRunner (single-threaded asyncio.Queue):                       │
│       probe → audio extract → transcribe → burn → done              │
│   - WhisperEngine (faster-whisper) + GPU/CPU fallback               │
│   - pythainlp syllable_tokenize for Thai                             │
│   - ffmpeg-python subprocess calls for burn (Windows-safe)          │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              │ subprocess (cwd=output_dir)
                              │ ffprobe → metadata
                              │ ffmpeg → audio.wav → burn
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Layer 3: ffmpeg / ffprobe (system binaries)                         │
│   - Audio extraction: -vn -ac 1 -ar 16000 -c:a pcm_s16le            │
│   - Subtitle burn-in: -vf ass=<bare-name> + encoder chain           │
│   - Encoder fallback: libx264 → h264_nvenc → mpeg4                  │
└─────────────────────────────────────────────────────────────────────┘
```

## 2. Process lifecycle

### 2.1 Startup (Tauri)

1. `main.rs` calls `clipforge_lib::run()` in `lib.rs`
2. Tauri builder initialises plugins (shell, dialog, fs)
3. `setup()` callback runs:
   - `port::find_free_port(55601, 100)` → port
   - `spawn_sidecar(port)` → child process
   - `port::wait_health(url, 15s)` → wait for /healthz 200
   - `app.manage(BackendInfo { url, port })`
   - Show main window, navigate to URL, focus
4. Window visible at `http://127.0.0.1:55601`

### 2.2 Teardown (Tauri)

1. User closes window → `WindowEvent::CloseRequested`
2. `state.0.lock()` → take `Child`
3. `child.kill()` (SIGKILL on Linux/macOS, TerminateProcess on Windows)
4. `child.wait()` (reap zombie)
5. Sleep 120ms to release port
6. Tauri exits

## 3. Backend lifecycle

### 3.1 Lifespan (FastAPI)

1. `lifespan()` async context manager runs:
   - Create `JobsStore()` (empty dict + listener sets)
   - Create `JobRunner(store, settings)`
   - `runner.start()` → spawn asyncio task `_loop()`
   - Store in `app.state.store`, `app.state.runner`, `app.state.settings`
   - Yield
2. On shutdown:
   - `await runner.stop()` → cancel `_loop()` task, await
   - Log "ClipForge backend stopped"

### 3.2 JobRunner loop

```python
async def _loop(self) -> None:
    while True:
        item = await self._queue.get()       # block until new job
        try:
            await self._run(**item)           # full pipeline
        except Exception as e:
            logger.exception(...)
        finally:
            self._queue.task_done()
```

The runner is a single async task — jobs are serialized. Concurrency can be added later if needed.

## 4. Job lifecycle

```
POST /jobs (multipart upload)
       │
       ▼
   queued
       │ save upload to uploads/{id}/input.{ext}
       │ probe → duration, has_audio
       │ runner.schedule(job_id, ...)
       │
       ▼
   probing ─────── ffprobe (duration, codec, audio track)
       │ has_audio=False → failed ("no audio")
       │
       ▼
   extracting_audio ─── ffmpeg → work_dir/{id}/audio.wav (16kHz mono PCM)
       │
       ▼
   transcribing ─── faster-whisper transcribe(audio.wav, language)
       │ progress: 0.1 + 0.55 * (seg.end / total)
       │ cues[] accumulated
       │ VAD filter removes silence
       │
       ▼
   ready (cues only) ───── if burn=False
       │ srt_path written
       │ export SRT/VTT available
       │
       ▼
   burning ─── (only if burn=True OR re_burning after cue edit)
       │ build ASS template + cues → work_dir/{id}.ass
       │ ffmpeg chain: libx264 → h264_nvenc → mpeg4
       │ progress: 0.7 + 0.3 * (encoder progress)
       │
       ▼
   done
       │ output_path set
       │ export MP4 available
       │
       ▼
   (any state) ─→ failed | cancelled
```

## 5. WebSocket protocol

**Endpoint:** `ws://127.0.0.1:55601/ws/jobs/{id}`

**Server behaviour:**
1. Accept connection
2. Subscribe to `JobsStore` for `{id}`
3. Immediately send current state (snapshot)
4. On every `store.update()` / `store.log_line()` for this job → broadcast full `Job` dict
5. Heartbeat: send `"ping"` text every 30s if no traffic
6. Client can send `"ping"` → server replies `"pong"`
7. On `WebSocketDisconnect` → unsubscribe

**Payload format (JSON):**

```json
{
  "id": "abc123def456",
  "filename": "video.mp4",
  "state": "transcribing",
  "progress": 0.42,
  "stage": "transcribing up to 12.4s",
  "message": "",
  "has_audio": true,
  "duration_sec": 28.5,
  "cue_count": 0,
  "cues": [],
  "error": "",
  "created_at": 1693497600.0,
  "updated_at": 1693497614.2,
  "video_path": "C:\\Users\\...\\uploads\\abc123def456\\input.mp4",
  "srt_path": "",
  "output_path": "",
  "log": ["extracting audio track", "loading whisper model=tiny", ...]
}
```

## 6. JobsStore design

```python
class Job:
    id: str = uuid4().hex[:12]   # 12-char hex, e.g. "abc123def456"
    state: str                   # queued | probing | extracting_audio | ...
    progress: float              # 0.0 - 1.0
    cues: list[dict]             # [{start, end, text}]
    log: list[str]               # bounded to 500 entries (FIFO)
    ...

class JobsStore:
    _jobs: dict[str, Job]
    _listeners: dict[str, set[callback]]   # per-job WebSocket callbacks
    _lock: asyncio.Lock                    # serialises mutations

    async def update(self, job_id, **fields):
        # 1. Acquire lock
        # 2. Mutate job
        # 3. Bump updated_at
        # 4. Release lock + broadcast (still inside lock for safety)
```

**Why no DB?** Local desktop tool, single user. Job state lives for the duration of the session. Restarting the app drops in-flight jobs — by design.

## 7. Whisper integration

```python
class WhisperEngine:
    _SUPPORTED = {"tiny", "base", "small", "medium", "large-v3", "large"}

    def _ensure_loaded(self):
        # Try GPU (cuda + float16) first
        # Fallback to CPU (cpu + int8) if CUDA DLLs missing
        # Raise if both fail

    def transcribe(audio_path, language, progress_callback):
        model = self._ensure_loaded()
        segments, info = model.transcribe(
            audio_path,
            language=language,         # or None for auto-detect
            beam_size=5,
            vad_filter=True,           # skip silence
            vad_parameters={"min_silence_duration_ms": 300},
        )
        for seg in segments:
            cues.append(Cue(start, end, text))
            progress_callback(seg.end / total, f"transcribed up to {seg.end:.1f}s")
        return cues
```

**Progress callback threading:** The callback runs in the **thread pool** (`asyncio.to_thread`). It cannot call `asyncio.create_task` directly — must use `asyncio.run_coroutine_threadsafe(coro, main_loop)` to schedule back to the main event loop.

## 8. Burn-in pipeline

```python
async def burn_subtitles(video_path, cues, output_path, ffmpeg_path, ass_template, progress):
    # 1. Write ASS to output_dir/clipforge_{stem}.ass (bare filename, no colon)
    # 2. chdir to output_dir (so ffmpeg can resolve ass= and -i relative paths)
    # 3. Try encoder chain:
    for enc in ["libx264", "h264_nvenc", "mpeg4"]:
        if enc not in available_encoders: continue
        cmd = [ffmpeg_path, "-y",
               "-i", absolute_video_path,    # absolute OK, no colon issue
               "-vf", "ass=" + bare_ass_name,  # bare filename OK
               "-c:a", "copy",
               *enc.args,
               "-movflags", "+faststart",
               absolute_output_path]
        proc = await asyncio.create_subprocess_exec(*cmd, cwd=output_dir, ...)
        if proc.returncode == 0 and output exists: return output_path
        # else: try next encoder
    raise RuntimeError("all encoders failed")
```

### 8.1 Why chdir + bare filename?

ffmpeg's `ass=PATH` filter on Windows is hostile:
- Backslashes are treated as escape chars (e.g. `\U` becomes a unicode escape, eating chars)
- Drive-letter colons (e.g. `C:\...`) are treated as filter-option separators

**Workaround:** Write ASS to the same dir as the output MP4, then pass the bare filename to ffmpeg and chdir to that dir. The absolute paths for `-i` (video) and output_path work because ffmpeg's input/output argument handling is more lenient than its filter syntax.

## 9. Configuration

`Settings` (pydantic-settings, `CLIPFORGE_` prefix):

```python
class Settings(BaseSettings):
    host: str = "127.0.0.1"
    port: int = 55601

    data_dir: Path       # default %LOCALAPPDATA%\ClipForge
    ffmpeg_path: str = ""
    ffprobe_path: str = ""

    whisper_model: str = "small"
    whisper_compute_type: str = "auto"
    whisper_models_dir: Path = data_dir / "models"

    max_upload_mb: int = 2048
    cors_origins: str = "http://127.0.0.1:55601"
```

`get_settings()` is `@lru_cache(maxsize=1)` — singleton. All `Path` derived dirs (`upload_dir`, `output_dir`, `work_dir`, `log_dir`, `whisper_models_dir`) are auto-created at startup.

## 10. Frontend ↔ Backend contract

Frontend uses **relative URLs** in both dev and prod (via Vite proxy in dev, Tauri serving from same port in prod).

```javascript
// src/api.js
function backendBase() {
  if (window.__CLIPFORGE_BACKEND__) return ...;  // override
  if (import.meta.env.VITE_BACKEND) return ...;  // explicit
  return "";                                     // same-origin (Vite proxy / Tauri)
}

fetch(`${backendBase()}/jobs`, { ... })          // → /jobs (works in both)
new WebSocket(`${wsBase()}/ws/jobs/${id}`)       // ws://localhost:5183/ws/... in dev
                                                 // ws://127.0.0.1:55601/ws/... in prod
```

**Vite dev proxy** (`src/vite.config.js`):

```js
server: {
  proxy: {
    '/jobs': 'http://127.0.0.1:55601',
    '/healthz': 'http://127.0.0.1:55601',
    '/runtime': 'http://127.0.0.1:55601',
    '/ws': { target: 'ws://127.0.0.1:55601', ws: true, changeOrigin: true },
  },
}
```

## 11. Why these tech choices?

| Decision | Why |
|---|---|
| Tauri 2 + WebView2 | Small bundle (~10 MB exe), native window, no Chromium runtime needed |
| FastAPI sidecar | Async-first, perfect for streaming upload + WebSocket; smaller than Django/Flask |
| PyInstaller | Bundles Python interpreter + all deps into one .exe — no Python install required for users |
| Vite + Vanilla JS | No build complexity, smallest bundle, 5-step wizard doesn't need React/Vue |
| pydantic-settings | Typed env-driven config, free `.env` support |
| In-memory jobs | No DB needed for single-user local tool — restart drops jobs |
| Whisper tiny default | Fast + good enough for English/Thai (verified 2 cues from TTS) |

## 12. Isolation guarantees (verified)

- ✅ No Python imports from outside `clipforge_backend/` package
- ✅ Backend uses port `55601` (parent uses `55501`)
- ✅ Backend writes to `%LOCALAPPDATA%\ClipForge\` only (not `<project>/data/`)
- ✅ Whisper models cached at `%LOCALAPPDATA%\ClipForge\models\`
- ✅ Tauri `identifier: io.clipforge.app` (not `studio.autosu.desktop`)
- ✅ Tauri bundle resources are self-contained — no shared config with parent project
- ✅ Both apps run side-by-side without conflict (verified)

## 13. Known limitations

| Limitation | Mitigation |
|---|---|
| Single-job serialization | Acceptable for local tool; can switch to semaphore later |
| In-memory state | Acceptable: by design, restart = clean slate |
| Bundled ffmpeg not included | User must have ffmpeg in PATH; auto-detected |
| No PyInstaller build tested yet | Need to run `build_sidecar.ps1` to verify exe size (~150-200 MB) |
| WebView2 Windows-only | Windows 10+ required (Win 11 has WebView2 pre-installed) |
