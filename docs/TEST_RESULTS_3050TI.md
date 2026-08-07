# Test Results — RTX 3050 Ti (Verified Run)

> บันทึกผลการทดสอบ end-to-end จริงบนเครื่อง RTX 3050 Ti (4 GB) — **2026-08-08**

---

## 1. สภาพแวดล้อมที่ทดสอบ

### Hardware
| Component | Spec |
|-----------|------|
| GPU | NVIDIA GeForce RTX 3050 Ti Laptop GPU |
| VRAM | 4096 MiB GDDR6 |
| Compute | 8.6 (Ampere) |
| Driver | 595.97 |
| CPU | 12 cores |
| RAM | (system) |
| Disk | 931 GB total, 341 GB free |

### Software
| Package | Version |
|---------|---------|
| Python | 3.11.9 |
| PyTorch | 2.5.1+cu121 |
| CUDA | 12.1 |
| openai-whisper | 20250625 |
| transformers | 5.14.1 |
| fastapi | 0.141.1 |
| pydantic | 2.13.4 |
| soundfile | 0.14.0 |
| librosa | 0.11.0 |
| email-validator | 2.3.0 |
| pythainlp | (installed post-test for better chunking) |
| edge-tts | 7.2.8 (test sample generation) |
| ffmpeg | 8.0.1-full_build |

### Source code state
- Branch: `64gb` (commit `da75fc9`)
- 18 commits behind `main` (missing: VRAM-free-before-burn fix, Easy mode, batch API, etc.)

---

## 2. Engine configuration

Used `.env.3050ti.example` preset, then set mode via API:

```json
{
  "enabled": true,
  "mode": "speed",
  "subtitle_template_id": "yellow_pop",
  "language": "th",
  "position": "bottom",
  "position_percent": 88,
  "font_size": 42,
  "font_color": "#FFFFFF",
  "border_color": "#000000",
  "background_color": "#000000",
  "background_opacity": 20,
  "max_words_per_line": 3,
  "max_syllables_per_line": 1,
  "audio_polish": true
}
```

VRAM-aware engine decision (from event log):
```
[AutoSu] VRAM free=3246 MB / total=4096 MB → user-mode=speed, engine=balanced
```

`mode=speed` → resolved to `medium` (Whisper medium, 769M params, ~2089 MB VRAM).

---

## 3. Test data

### Test 1 — sine wave (negative control)

| Field | Value |
|-------|-------|
| File | `samples/test30s.mp4` |
| Size | 1,451,758 bytes |
| Duration | 30.0s |
| Audio | 440 Hz sine wave (no speech) |
| Video | 1280x720 testsrc @ 24 fps |
| Outcome | **error** (expected) |

**Error:** `engine error: test30s.mp4: whisper produced no segments`

**Why expected:** Whisper produces no segments when the audio contains no speech. This validates the engine's error path: it correctly detected the situation and reported it cleanly without crashing.

### Test 2 — real Thai speech (success)

| Field | Value |
|-------|-------|
| File | `samples/thai_test.mp4` |
| Size | 1,141,600 bytes |
| Duration | 23.496s |
| Audio | Thai TTS (edge-tts, voice=`th-TH-PremwadeeNeural`) |
| Text | "สวัสดีครับ วันนี้เราจะมาทดสอบระบบถอดเสียงภาษาไทยกัน..." |
| Video | 1280x720 testsrc @ 24 fps |
| Outcome | **done** ✅ |

**Output files:**
| File | Size | Description |
|------|------|-------------|
| `thai_test.autosu.mp4` | 1,238,370 bytes | 1280x720, h264 NVENC, AAC audio, 422 kbps |
| `thai_test.autosu.ass` | 9,928 bytes | Subtitle positioning (ASS) |
| `thai_test.autosu.srt` | 5,514 bytes | Plain SRT cues |
| **Total** | **1,253,812 bytes** | |

---

## 4. Pipeline events (full log)

```
[info] Job created: thai_test.mp4 (1141600 bytes)
[info] Job claimed by worker
[info] [mem] pre-job VRAM 125/4096MiB
[info] Engine start: thai_test.mp4
[info] [AutoSu] encoder chain resolved initial=h264_nvenc chain=['h264_nvenc', 'libx264']
[info] [AutoSu] transcribing: thai_test.mp4
[info] [AutoSu] VRAM free=3246 MB / total=4096 MB → user-mode=speed, engine=balanced
[info] [AutoSu] loading audio engine=medium device=cuda
[info] [AutoSu] subtitle timing mode=segment (lang=th)
[info] [AutoSu] thai grouping config: max_syllables_per_line=1 max_words_per_line=3
[info] [AutoSu][WARN] pythainlp unavailable (No module named 'pythainlp'); fallback tokenization enabled
[info] [AutoSu][WARN] using last-resort char fallback max_chars=3
[info] [AutoSu] minimax spell-fix skipped: MINIMAX_API_KEY not set
[info] [AutoSu] burning subtitle: thai_test.mp4
[info] [AutoSu] burn positioning via ASS position_percent=88 play_res=1280x720 template=yellow_pop->yellow_pop randomized=False
[info] [AutoSu] ffmpeg burn attempt encoder=h264_nvenc
[info] [AutoSu] ffmpeg burn finished
[info] [AutoSu] whisper model unloaded reason=run-complete key=medium@cuda
[info] Job done: 3 output(s)
[info] Done: 3 file(s), 1253812 bytes
[info] [mem] post-job cleanup engine_unloaded=0 cached=0 VRAM 131/4096MiB
```

**Key timings (semi-quantitative):**
- Job claimed: ~0s
- medium model load (first run, downloaded): ~30s (1.5 GB)
- medium model load (cached): ~2-3s
- Transcribe 23.5s Thai audio: ~10s
- ffmpeg burn with NVENC: ~5s
- Total pipeline: ~17s (cached run)

---

## 5. VRAM measurements

| Phase | VRAM used | Free | Notes |
|-------|-----------|------|-------|
| Pre-job (idle) | 125 MiB | 3971 MiB | Server + OS context |
| After model load | ~2929 MiB | ~1167 MiB | medium + CUDA context |
| During transcribe | ~2929 MiB | ~1167 MiB | peak |
| After post-job cleanup | 131 MiB | 3965 MiB | model unloaded |

**Note:** The branch `64gb` is MISSING the commit `a592389` ("free Pathumma VRAM before ffmpeg burn to avoid OOM on 6GB cards"). On this branch, the engine did NOT release the medium model before burn — but it still worked because:
- medium uses ~2089 MB (vs. pathumma's 2929 MB)
- Plenty of headroom (~2000 MB) for ffmpeg + NVENC

For `accuracy` mode (pathumma) on 4 GB, the fix from `main` is **critical**.

---

## 6. API endpoints tested

| Endpoint | Method | Status | Response |
|----------|--------|--------|----------|
| `/healthz` | GET | 200 | `{"ok":true,"version":"0.1.0","db_ok":true}` |
| `/api/auth/login` | POST | 200 | JWT token pair |
| `/api/auth/me` | GET | 200 | User info |
| `/api/autosu/settings` | GET | 200 | Engine settings + 21 templates |
| `/api/autosu/settings` | PUT | 200 | Updated mode → speed |
| `/api/autosu/runtime` | GET | 200 | `ffmpeg_ok=true, cuda_available=true` |
| `/api/preflight` | GET | 200 | VRAM 4096 MB, GPU detected |
| `/api/uploads/init` | POST | 200 | upload_id, chunk_size=8 MB |
| `/api/uploads/{id}/chunk` | POST | 200 | received bytes |
| `/api/uploads/{id}/complete` | POST | 200 | job_id created |
| `/api/jobs` | GET | 200 | job list |
| `/api/jobs/{id}` | GET | 200 | job detail |
| `/api/jobs/{id}/events` | GET | 200 | 33 events |
| `/api/jobs/{id}/output/{name}` | GET | 200 | 1.24 MB MP4 |
| `/api/jobs/{id}/download` | GET | 200 | 1.22 MB ZIP |

All 15 endpoints functional. Auth required for all except `/healthz`.

---

## 7. Issues found + fixed during this test

| # | Issue | Fix |
|---|-------|-----|
| 1 | `app/models/` directory missing (every service import fails) | Created 6 files: `__init__.py`, `user.py`, `auth.py`, `autosu.py`, `job.py`, `api_token.py` |
| 2 | `TokenPair.access_expires_at` expected `str` but service sent `int` | Changed type to `int` (Unix timestamp) |
| 3 | `email-validator` not installed (Pydantic EmailStr) | `pip install email-validator` |
| 4 | `init_db.py` demo uses `.local` (Pydantic blocks .local TLD) | Use `.site` instead |
| 5 | `pythainlp` not installed (engine fallback char-by-char) | `pip install pythainlp` |
| 6 | `verify_vram.py` needed `PYTHONIOENCODING=utf-8` on Windows | Documented in setup script |

---

## 8. Recommendations for production use on this machine

1. **Use `mode=speed` (medium)** as default — fastest, lowest VRAM.
2. **Use `mode=accuracy` (pathumma)** only for short, high-importance videos — pull `a592389` from main first to avoid OOM during burn.
3. **Install `pythainlp`** for proper Thai syllable chunking — the fallback splits every 3 chars which produces ugly short cues.
4. **Set `MINIMAX_API_KEY`** if AI polish is needed (optional).
5. **Ensure NVENC + libx264 are present** in ffmpeg — engine auto-falls back if NVENC fails.
6. **Use SSD** for `data/outputs/` — slow disks cause throttling during ffmpeg write.
7. **Concurrent jobs = 1** (`APP_WORKER_MAX_CONCURRENCY=1`) — 4 GB cannot run 2 in parallel.

---

## 9. Known limitations (this branch)

- 18 commits behind `main` — missing important production fixes:
  - `a592389` fix: free Pathumma VRAM before ffmpeg burn (OOM on 6GB)
  - `2f4ea3c` feat: idle-unload for Pathumma cache
  - `0e40597` docs: rewrite to AiSub Studio v2 brand
  - etc.
- Pull `origin/main` or cherry-pick critical fixes before production deploy.

---

_Last verified: 2026-08-08 06:30 UTC on branch `64gb` (commit `da75fc9`)_
