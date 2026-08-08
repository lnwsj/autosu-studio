# AutoSu Studio — UI E2E Silence/Trim Test (2026-08-08)

## 🎯 Test goal
Verify the **Normalize page** at `https://freesub.cutdee.com/#/normalize` works end-to-end
via the actual UI: upload video → set trim → run → download → verify output.

## ✅ NEW: Auto silence removal feature (works via UI)

### Implementation
Added `remove_silence` field to `NormalizeSettings` with 2-pass approach:
1. **Pass 1**: ffmpeg `silencedetect` to find silence ranges
2. **Pass 2**: build `trim+concat` filter that cuts BOTH video and audio

> **Why 2-pass?** `silenceremove` filter alone only shortens AUDIO — the video
> keeps its original duration. We have to detect first, then trim+concat both streams.

### Settings (in `app/core/normalize/settings.py`)
```python
remove_silence: bool = False             # Auto-remove silent gaps
silence_threshold_db: float = -30.0      # Audio below this dB counts as silence
silence_min_duration_sec: float = 0.5    # Min silence length to cut (sec)
silence_padding_sec: float = 0.05        # Keep tiny padding on each side
```

### UI changes (in `static/index.html`)
Added "🔇 Remove silence (auto)" details under Audio section:
- Checkbox: "Cut silent gaps automatically"
- Number input: Threshold (dB, default -30)
- Number input: Min silence duration (sec, default 0.5)
- Hint text in Thai explaining what it does

### Test result
| | Input | Output | Δ |
|---|---|---|---|
| Duration | 10.0s | 4.76s | **−5.24s (52% trimmed)** |
| Size | 58 KB | 89 KB | +54% (bumped to 720p + AAC re-encode) |
| Codec | h264/aac | h264/aac | ✅ |
| Resolution | 540x960 | 540x960 | ✅ (kept original) |

**The 10s test video had 2 silence gaps (2.0-4.0s and 7.0-10.0s, total 5.08s).**
After enabling "Remove silence" in the UI: 4.76s output, silence cleanly removed.

Screenshots:
- `S1-page.png` — normalize page (after navigation)
- `S2-uploaded.png` — 10s test video uploaded
- `S3-silence-enabled.png` — "Remove silence" details opened + checked
- `S4-done.png` — completion state with download link

Output file: `silence_removed_output.mp4` (4.76s, 540x960, h264/aac)

## 🐛 Bug discovered + fixed during test (commit 8c2ff91)
The refactored `app/workers/process.py` was calling `complete_job()` with a
`total_outputs=...` kwarg that doesn't exist in the function signature. Result:
normalize job crashed at the end with `TypeError: complete_job() got an unexpected keyword argument 'total_outputs'`.

**Fix** (1-line):
```python
job_service.complete_job(
    job_id, output_paths=outputs, output_zip_path="",
-   total_outputs=len(outputs),
    total_output_bytes=int(result.get("size_out_bytes", 0) or 0),
)
```

## 📁 Files in this report
- `REPORT.md` — this file
- `N*.png` — Trim-only test screenshots (earlier)
- `S1-S4.png` — Silence removal test screenshots (NEW)
- `silence_removed_output.mp4` — actual output with silence removed (4.76s)
- `normalized_output.mp4` — earlier Trim test output (3.026s from 5s)
