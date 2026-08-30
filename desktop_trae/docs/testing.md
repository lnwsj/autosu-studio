# ClipForge — Testing Guide

> Last verified: 2026-08-31 (Playwright headless E2E, all 9 steps passed)

## Test pyramid

```
            ┌─────────────────┐
            │  E2E (Playwright)│ ← 1 test, full UI flow
            └────────┬────────┘
                     │
            ┌────────▼────────┐
            │   Unit (pytest)  │ ← 9 tests, backend modules
            └─────────────────┘
```

---

## Unit tests

### What they cover

| File | Tests | What |
|---|---|---|
| `test_smoke.py` | 3 | Health, runtime, jobs list endpoints |
| `test_srt.py` | 3 | SRT/VTT serializer format |
| `test_tokens.py` | 3 | Thai syllable tokenization |

### Run

```powershell
cd backend
python -m pip install pytest pytest-asyncio
python -m pytest tests/test_*.py -v
```

**Expected output:**
```
tests\test_smoke.py::test_healthz PASSED                          [ 11%]
tests\test_smoke.py::test_runtime PASSED                          [ 22%]
tests\test_smoke.py::test_jobs_empty PASSED                       [ 33%]
tests\test_srt.py::test_srt_format PASSED                         [ 44%]
tests\test_srt.py::test_vtt_format PASSED                         [ 55%]
tests\test_srt.py::test_empty_cues PASSED                         [ 66%]
tests\test_tokens.py::test_split_thai_empty PASSED                [ 77%]
tests\test_tokens.py::test_split_thai_basic PASSED                [ 88%]
tests\test_tokens.py::test_chunk_lines PASSED                    [100%]
============================== 9 passed in 0.98s ==============================
```

### Notes

- `pyproject.toml` configures `asyncio_mode = "auto"` so `async def test_*` works without decorators
- Uses `httpx.ASGITransport` for in-process FastAPI testing (no live server needed)
- No DB / no real ffmpeg needed for unit tests

---

## E2E test (Playwright)

### What it covers

Full UI flow in a real headless Chromium browser:

1. Open Vite dev URL
2. Drop a real video file into the dropzone
3. Verify configure panel appears
4. Click Start → upload via XHR (progress visible)
5. Wait for transcribe + burn pipeline (real Whisper!)
6. Verify edit panel shows transcribed cues
7. Click Next → export panel
8. Download MP4, SRT, VTT via Playwright's fetch API
9. Capture screenshots at every step
10. Assert: no console errors, no network errors (except intentional 404s)

### Run

**Prerequisites:**

```powershell
python -m pip install playwright
python -m playwright install chromium
```

The first run also downloads the Whisper `tiny` model (~75 MB) to `%LOCALAPPDATA%\ClipForge\models\`.

**Start backend + frontend in separate terminals:**

```powershell
# Terminal 1
cd backend
python -m clipforge_backend --port 55601 --log-level WARNING

# Terminal 2
cd src
npm run dev
```

**Run E2E:**

```powershell
# Terminal 3
cd backend
python tests/e2e_browser.py
```

### Expected output

```
[1] navigate http://127.0.0.1:5183/
    -> screenshot saved: 01_landing.png
    -> title: 'ClipForge — Subtitle Studio'

[2] upload file C:\Users\admin\AppData\Local\Temp\clipforge_e2e.mp4
    -> screenshot saved: 02_configure.png
    -> preflight: '✓ Ready — small model, with burn-in, 0.1 MB.'

[3] configure: model=tiny, burn=true

[4] click Start (upload + transcribe + burn)
    -> screenshot saved: 03_uploading.png

[5] wait for transcribe+burn to complete (up to 180s)...
    -> screenshot saved: 04_edit.png (edit panel visible)
    -> 2 cue rows in editor

[6] jump to export panel
    -> screenshot saved: 06_export.png
    -> mp4 href: '/jobs/c58cc3513031/export/mp4'
    -> srt href: '/jobs/c58cc3513031/export/srt'
    -> vtt href: '/jobs/c58cc3513031/export/vtt'

[7] download MP4
    -> status=200 size=75677 saved=...\test-output\downloaded.mp4

[8] download SRT
    -> status=200 bytes=147
    -> preview: '1\r\n00:00:00,000 --> 00:00:02,000\r\nThis is a test of clip forge.\r\n\r\n2\r\n00:00:02,000 --> 00:00:05,060\r\nThe quick brown fox jumps over the lazy dog.\r\n'

[9] download VTT
    -> status=200 bytes=148
    -> preview: 'WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\nThis is a test of clip forge.\n\n2\n00:00:02.000 --> 00:00:05.060\nThe quick brown fox jumps over the lazy dog.\n'

[10] console messages
    (no console errors)

[11] network errors (status >= 400)
    (no network errors)

DONE.
```

### Test video creation

The default test video is a 5-second MP4 with TTS-generated English audio:

```powershell
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice("Microsoft David Desktop")
$tmp = "$env:TEMP\cf_speech.wav"
$s.SetOutputToWaveFile($tmp)
$s.Speak("This is a test of ClipForge. The quick brown fox jumps over the lazy dog.")
$s.Dispose()

$mp4 = "$env:TEMP\clipforge_e2e.mp4"
& "C:\ffmpeg\bin\ffmpeg.exe" -y -f lavfi -i "color=c=teal:s=640x360:d=5" `
    -i $tmp -c:v libx264 -c:a aac -b:a 128k -shortest $mp4
```

You can override with a custom video:
```powershell
python tests/e2e_browser.py C:\path\to\myvideo.mp4
```

### Output artifacts

After the test, `test-output/` contains:

```
test-output/
├── 01_landing.png          # Initial UI
├── 02_configure.png        # Configure panel after drop
├── 03_uploading.png        # Progress panel during upload
├── 04_edit.png             # Cue editor with transcribed cues ← KEY
├── 05_progress_stuck.png   # (only if pipeline fails)
├── 06_export.png           # Export panel with video preview
├── downloaded.mp4          # Burned video (~75 KB for 5-sec test)
├── downloaded.srt          # SRT subtitle (~150 bytes)
├── downloaded.vtt          # WebVTT subtitle (~150 bytes)
└── e2e_log3.txt            # Full console log
```

### Screenshots

![Landing](../../test-output/01_landing.png)
![Edit cues](../../test-output/04_edit.png)
![Export](../../test-output/06_export.png)

### Performance

| Phase | Time |
|---|---|
| Whisper tiny first download | ~30-60s |
| Transcription (5-sec TTS) | ~5-10s |
| Burn (libx264) | ~2-5s |
| **Total** | ~40-80s |

---

## Manual smoke test

If you don't want to run the automated test:

```powershell
# 1. Start backend
cd backend
python -m clipforge_backend --port 55601

# 2. Start frontend
cd src
npm run dev

# 3. Open browser
start http://127.0.0.1:5183/

# 4. Drop any video file with audio
# 5. Click Start
# 6. Verify cues appear in editor
# 7. Click Next → verify MP4/SRT/VTT download tiles
```

---

## Regression checklist

When making changes, re-run:

```powershell
# Backend unit tests
cd backend && python -m pytest tests/test_*.py

# E2E (full flow)
python tests/e2e_browser.py

# Manual: test all 5 wizard steps in real browser
```

---

## CI integration

For GitHub Actions:

```yaml
- name: Unit tests
  run: |
    cd desktop_trae/backend
    pip install -r requirements.txt pytest pytest-asyncio
    pytest tests/test_*.py -v

- name: E2E test
  run: |
    cd desktop_trae/backend
    pip install playwright
    playwright install chromium
    # Start backend + frontend in background
    python -m clipforge_backend --port 55601 &
    cd ../src && npm install && npm run dev &
    sleep 10
    python tests/e2e_browser.py
```

---

## Known limitations of the E2E

- Uses `tiny` model only (fastest, ~75 MB). For `medium`/`large`, increase the `wait_for_selector` timeout in `e2e_browser.py`.
- TTS-generated audio is cleaner than real speech — Whisper may struggle with noisy real-world audio
- Pink noise or sine wave audio produces 0 cues (VAD filters silence/noise) — use real speech for testing

---

## Adding new tests

### Backend unit test

```python
# tests/test_myfeature.py
from clipforge_backend.core.srt import cues_to_srt

def test_my_feature():
    cues = [{"start": 0, "end": 1, "text": "Hi"}]
    assert "Hi" in cues_to_srt(cues)
```

### E2E step

Add to `tests/e2e_browser.py`:

```python
# After step 9:
print("\n[12] test custom step")
elem = await page.locator("#my-element")
assert await elem.count() == 1
await page.screenshot(path=str(OUT / "07_custom.png"))
```

Run: `python tests/e2e_browser.py` — output goes to `test-output/`.
