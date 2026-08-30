# ClipForge Backend API Reference

> All endpoints verified working on 2026-08-31 with E2E test.
> Base URL: `http://127.0.0.1:55601` (production) / `http://127.0.0.1:5183` (Vite dev with proxy)
> Interactive docs: `http://127.0.0.1:55601/api/docs` (Swagger UI)

## Table of contents

- [System](#system)
  - [`GET /healthz`](#get-healthz)
  - [`GET /runtime`](#get-runtime)
- [Jobs](#jobs)
  - [`POST /jobs`](#post-jobs)
  - [`GET /jobs`](#get-jobs)
  - [`GET /jobs/{id}`](#get-jobsid)
  - [`DELETE /jobs/{id}`](#delete-jobsid)
- [Subtitles](#subtitles)
  - [`GET /jobs/{id}/cues`](#get-jobsidcues)
  - [`PUT /jobs/{id}/cues`](#put-jobsidcues)
- [Exports](#exports)
  - [`GET /jobs/{id}/export/srt`](#get-jobsidexportsrt)
  - [`GET /jobs/{id}/export/vtt`](#get-jobsidexportvtt)
  - [`GET /jobs/{id}/export/mp4`](#get-jobsidexportmp4)
- [WebSocket](#websocket)
  - [`WS /ws/jobs/{id}`](#ws-wsjobsid)
- [Error codes](#error-codes)

---

## System

### `GET /healthz`

Liveness probe.

**Response 200:**
```json
{ "status": "ok" }
```

Used by the Tauri shell during startup to wait until the backend is ready.

---

### `GET /runtime`

System runtime info — ffmpeg paths, whisper model, data dir.

**Response 200:**
```json
{
  "ffmpeg_path": "C:\\ffmpeg\\bin\\ffmpeg.EXE",
  "ffmpeg_ok": true,
  "ffprobe_path": "C:\\ffmpeg\\bin\\ffprobe.EXE",
  "whisper_model": "small",
  "data_dir": "C:\\Users\\admin\\AppData\\Local\\ClipForge",
  "version": "0.1.0"
}
```

If `ffmpeg_ok` is `false`, the UI should warn the user that video processing won't work.

---

## Jobs

### `POST /jobs`

Upload a video and start transcribe + optional burn pipeline.

**Request:** `multipart/form-data`

| Field | Type | Default | Description |
|---|---|---|---|
| `file` | file | required | Video file (mp4, mov, mkv, webm, m4v) |
| `model` | string | `small` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3` |
| `language` | string | `th` | Language code (ISO 639-1) or empty for auto-detect |
| `burn` | string | `true` | `true` / `false` — whether to burn subtitles into MP4 |

**Example (curl):**
```bash
curl -X POST http://127.0.0.1:55601/jobs \
  -F "file=@video.mp4" \
  -F "model=tiny" \
  -F "language=en" \
  -F "burn=true"
```

**Response 200:**
```json
{
  "job_id": "abc123def456",
  "filename": "video.mp4"
}
```

**Errors:**
- `400 empty file` — file size is 0
- `413 file too large (> {mb} MB)` — exceeds `CLIPFORGE_MAX_UPLOAD_MB`
- `500 ffmpeg not found` — ffmpeg binary not detected (and `CLIPFORGE_FFMPEG_PATH` not set)

---

### `GET /jobs`

List all jobs in the in-memory store (newest first).

**Response 200:**
```json
{
  "jobs": [
    {
      "id": "abc123def456",
      "filename": "video.mp4",
      "state": "done",
      "progress": 1.0,
      "stage": "done",
      "message": "",
      "has_audio": true,
      "duration_sec": 28.5,
      "cue_count": 12,
      "error": "",
      "created_at": 1693497600.0,
      "updated_at": 1693497614.2,
      "video_path": "C:\\...\\uploads\\abc123def456\\input.mp4",
      "srt_path": "C:\\...\\outputs\\abc123def456.srt",
      "output_path": "C:\\...\\outputs\\abc123def456.mp4"
    },
    ...
  ]
}
```

Note: `cues` and `log` arrays are **stripped** from list responses to keep payload small. Use `GET /jobs/{id}` for full details.

---

### `GET /jobs/{id}`

Get full job state including cues and log.

**Response 200:**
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
  "cue_count": 5,
  "cues": [
    { "start": 0.0, "end": 2.5, "text": "Hello world" },
    { "start": 2.5, "end": 5.0, "text": "How are you" },
    ...
  ],
  "error": "",
  "created_at": 1693497600.0,
  "updated_at": 1693497614.2,
  "video_path": "C:\\...\\uploads\\abc123def456\\input.mp4",
  "srt_path": "",
  "output_path": "",
  "log": [
    "extracting audio track",
    "loading whisper model=tiny",
    "transcribed up to 12.4s"
  ]
}
```

**Errors:**
- `404 job not found`

**States:**
- `queued` — initial state, just created
- `probing` — ffprobe analyzing the video
- `extracting_audio` — ffmpeg extracting audio track
- `transcribing` — Whisper decoding + transcribing
- `ready` — transcription done, cues available, no burn requested
- `burning` — ffmpeg burning subtitles into MP4
- `re_burning` — re-burn after cue edit
- `done` — finished, output ready
- `failed` — pipeline errored, see `error` field
- `cancelled` — user cancelled via `DELETE`

---

### `DELETE /jobs/{id}`

Cancel job (if not done) and delete output files.

**Response 200:**
```json
{ "ok": true }
```

**Errors:**
- `404 job not found`

Behaviour:
- Sets state to `cancelled`
- Removes video, SRT, and MP4 files from disk
- Removes from in-memory store
- Connected WebSocket subscribers are unsubscribed on next message

---

## Subtitles

### `GET /jobs/{id}/cues`

Get current cues for a job.

**Response 200:**
```json
{
  "job_id": "abc123def456",
  "cues": [
    { "start": 0.0, "end": 2.5, "text": "Hello world" },
    { "start": 2.5, "end": 5.0, "text": "How are you" }
  ]
}
```

**Errors:**
- `404 job not found` or `404 cues not available`

---

### `PUT /jobs/{id}/cues`

Replace cues and re-burn the video asynchronously.

**Request body:**
```json
{
  "cues": [
    { "start": 0.0, "end": 2.5, "text": "Edited text here" },
    { "start": 3.0, "end": 5.0, "text": "Another line" }
  ]
}
```

**Response 200:**
```json
{
  "ok": true,
  "job_id": "abc123def456",
  "state": "re_burning"
}
```

Side effects:
- SRT file rewritten immediately
- Job state → `re_burning`
- Background task burns new MP4 (if `output_path` is set)
- WebSocket subscribers receive progress updates

**Errors:**
- `404 job not found`

---

## Exports

### `GET /jobs/{id}/export/srt`

Download SRT subtitle file.

**Response 200:**
- `Content-Type: application/x-subrip`
- `Content-Disposition: attachment; filename="video.srt"`

Body:
```
1
00:00:00,000 --> 00:00:02,500
Hello world

2
00:00:02,500 --> 00:00:05,000
How are you
```

If `srt_path` is missing but `cues` are available, the SRT is generated on-the-fly from cues.

**Errors:**
- `404 job not found` or `404 no cues available`

---

### `GET /jobs/{id}/export/vtt`

Download WebVTT subtitle file (always generated on-the-fly from cues).

**Response 200:**
- `Content-Type: text/vtt`
- `Content-Disposition: attachment; filename="video.vtt"`

Body:
```
WEBVTT

1
00:00:00.000 --> 00:00:02.500
Hello world

2
00:00:02.500 --> 00:00:05.000
How are you
```

**Errors:**
- `404 job not found` or `404 no cues available`

---

### `GET /jobs/{id}/export/mp4`

Download burned MP4 video.

**Response 200:**
- `Content-Type: video/mp4`
- `Content-Disposition: attachment; filename="video_subtitled.mp4"`

Body: MP4 binary stream

**Errors:**
- `404 job not found`
- `404 output not ready` — burn hasn't completed yet

---

## WebSocket

### `WS /ws/jobs/{id}`

Subscribe to real-time job updates.

**Connect:**
```
ws://127.0.0.1:55601/ws/jobs/{id}
```

**Server → Client messages:**

1. **Snapshot** (immediately after connect):
```json
{
  "id": "abc123def456",
  "state": "transcribing",
  "progress": 0.42,
  "stage": "transcribing up to 12.4s",
  ...
}
```

2. **State updates** (on every store mutation):
```json
{
  "id": "abc123def456",
  "state": "done",
  "progress": 1.0,
  "stage": "done",
  ...
}
```

3. **Heartbeat** (every 30s if no other traffic):
```
ping
```

**Client → Server messages:**

- `ping` → server replies `pong` (text frame)
- `pong` → server heartbeat response

**Lifecycle:**
- Server unsubscribes on `WebSocketDisconnect`
- Multiple clients can subscribe to the same job
- Subscribers receive the full `Job` dict on every update (not diffs — keep it simple)

---

## Error codes

Standard FastAPI HTTP errors:

| Code | When |
|---|---|
| 400 | Bad request (empty file, invalid path) |
| 404 | Job not found, cues not available, output not ready |
| 413 | File too large |
| 422 | Validation error (Pydantic) |
| 500 | Internal error (ffmpeg crash, transcribe error, etc.) |

Error response format:
```json
{ "detail": "human-readable message" }
```

---

## State machine

```
                  ┌────────────┐
        POST ───► │  queued    │
                  └─────┬──────┘
                        │
                  ┌─────▼──────┐
                  │  probing   │──── has_audio=False ──► failed
                  └─────┬──────┘
                        │
                  ┌─────▼────────────┐
                  │ extracting_audio │
                  └─────┬────────────�
                        │
                  ┌─────▼──────────┐
                  │ transcribing   │──── whisper error ──► failed
                  └─────┬──────────┘
                        │
              ┌─────────┴──────────┐
              │ burn=False         │ burn=True OR re-burn
              ▼                    ▼
        ┌──────────┐         ┌──────────┐
        │  ready   │         │ burning  │──── ffmpeg error ──► failed
        └─────┬────┘         └─────┬────┘
              │                    │
              │ DELETE             │
              ▼                    ▼
        cancelled              ┌───────┐
                               │ done  │──── DELETE
                               └───┬───┘
                                   │
                                   ▼
                              cancelled
```

---

## Performance notes

- **Upload**: streaming, no full-file buffering in memory
- **Transcribe progress**: emitted per segment (not per audio chunk), so resolution depends on cue density
- **WebSocket**: one full snapshot per update (acceptable for job size ~few KB)
- **In-memory store**: O(1) lookup by job ID; bounded by app lifetime

For multi-user / persistence needs, see the [Out-of-Scope section](../README.md#how-it-differs-from-autosu-studio-parent-project) in README.
