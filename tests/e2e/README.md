# E2E Tests — AutoSu Studio

End-to-end browser tests using Playwright + Chromium.

## What's tested

### `test_websocket_retry.py` (v0.5.1+)

Verifies the two Tier-1 features ship correctly end-to-end:

1. **WebSocket Real-time Progress** (`/ws/jobs/{id}?token=...`)
   - WS connection opens on job detail page
   - `🟢 Live` badge shows with "WebSocket connected" tooltip
   - `⚫ Idle` badge shows when WS disconnects after job done
   - 9+ frames received in 120s window (ready / progress / done)

2. **Per-phase Retry UI**
   - 3 buttons render: 🎙 Re-transcribe / 🔥 Re-burn / 🔄 Full re-run
   - IDs: `jd-retry-transcribe` / `jd-retry-burn` / `jd-retry-all`
   - Re-burn conditionally disabled when no cues
   - Click triggers new WS activity

## Running

### Standalone (against production)

```bash
# From repo root
.venv/bin/python tests/e2e/test_websocket_retry.py
```

### Against local dev server

```bash
AUTOSU_E2E_URL=http://localhost:55501 .venv/bin/python tests/e2e/test_websocket_retry.py
```

### With pytest

```bash
.venv/bin/pytest tests/e2e/test_websocket_retry.py -v
```

### Non-headless (see browser)

```bash
.venv/bin/python tests/e2e/test_websocket_retry.py --no-headless
```

### JSON output (for CI)

```bash
.venv/bin/python tests/e2e/test_websocket_retry.py --json
```

## Environment

| Variable | Default | Description |
|---|---|---|
| `AUTOSU_E2E_URL` | `https://freesub.cutdee.com` | Base URL |
| `AUTOSU_E2E_HEADLESS` | `1` | `0` to show browser |
| `AUTOSU_E2E_VIDEO` | `0` | `1` to record video |
| `CHROMIUM_PATH` | `/root/.cache/ms-playwright/chromium-1223/...` | Browser binary |

## Artifacts

After each run:
- `screenshots/ws_retry/01_landing.png` — first page load
- `screenshots/ws_retry/02_job_detail.png` — job detail (WS connecting)
- `screenshots/ws_retry/04_done.png` — job detail (done)
- `screenshots/ws_retry/06_reburn.png` — after Re-burn click
- `screenshots/ws_retry/07_final.png` — final state

## CI Integration

```yaml
# .github/workflows/e2e.yml
- name: E2E tests
  env:
    AUTOSU_E2E_URL: https://staging.autosu.example.com
  run: |
    pip install playwright pytest
    python -m playwright install chromium
    pytest tests/e2e/ -v --tb=short
```

## Report

Full v0.5.1 E2E report: [`docs/e2e_reports/playwright_v0.5.1_20260809/REPORT.md`](../../docs/e2e_reports/playwright_v0.5.1_20260809/REPORT.md)
