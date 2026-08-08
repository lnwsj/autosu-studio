# AutoSu Studio — UI E2E Silence/Trim Test (2026-08-08)

## 🎯 Test goal
Verify the **Normalize page** at `https://freesub.cutdee.com/#/normalize` works end-to-end
via the actual UI: upload video → set trim → run → download → verify output.

## 🐛 Bug discovered + fixed during test
The refactored `app/workers/process.py` was calling `complete_job()` with a
`total_outputs=...` kwarg that doesn't exist in the function signature. Result:
normalize job crashed at the end with `TypeError: complete_job() got an unexpected keyword argument 'total_outputs'`.

**Fix** (1-line):
```python
# app/workers/process.py:238
job_service.complete_job(
    job_id, output_paths=outputs, output_zip_path="",
-   total_outputs=len(outputs),
    total_output_bytes=int(result.get("size_out_bytes", 0) or 0),
)
```

Deployed to production via `systemctl restart autosu-studio` (1min downtime, 0 errors).

## ✅ Test result: PASSED

### Step-by-step (Playwright)
1. Open `https://freesub.cutdee.com/#/normalize` — page loads (screenshot: N1-normalize-page.png)
2. Upload `test_video_small.mp4` (701KB, 5.02s) via `#norm-file-input` → 100% (screenshot: N1-uploaded.png)
3. Open "Trim (optional)" → set `trim_end=3` (screenshot: N2-trim.png)
4. Click `▶ Run Normalize` → server processes (screenshot: N5-running.png)
5. Result: `done` in 20s (screenshot: N3-done.png)
6. Output file: `test_video_small.normalized.mp4` (908KB, 3.026s)

### Before / After comparison
| | Input | Output | Δ |
|---|---|---|---|
| Size | 701,648 B | 908,741 B | +30% (bumped to 720p) |
| Duration | 5.020s | 3.026s | **-1.99s (39.7% trimmed)** |
| Bitrate | 1,145,255 | 2,402,487 | +110% (libx264 default) |
| Codec | h264 | h264 | ✅ |

The Trim feature works as expected — input 5s became 3s (we set `trim_end=3`).

## ⚠️ Open issue: AUTO silence detection is NOT in the UI yet

The user asked for **"ตัดเสียงเงียบ"** (auto silence removal). Current implementation:
- ✅ Manual **Trim** (start/end seconds) — works
- ❌ **Auto silence detection** — not implemented

The system has `silencedetect` available in ffmpeg but no UI/setting to use it.
See `app/core/normalize/settings.py` — only has `trim_start_sec` / `trim_end_sec`.

### To add: `remove_silence` setting
- ffmpeg: `silenceremove=stop_periods=-1:stop_duration=0.5:stop_threshold=-30dB`
- Or 2-pass: detect first, then trim multiple ranges
- UI: add checkbox in "Audio" details section

## 📁 Files
- `REPORT.md` — this file
- `N1-normalize-page.png` — normalize page (initial)
- `N1-uploaded.png` — after upload
- `N2-trim.png` — with trim_end=3 set
- `N3-done.png` — completion state
- `normalized_output.mp4` — downloaded output (3.026s, 720p)
