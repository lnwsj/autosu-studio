# Playwright E2E Test Report — AutoSu Studio v0.5.1

**Date**: 2026-08-09
**URL**: https://freesub.cutdee.com/#/jobs/{id}
**Tested**: WebSocket Real-time Progress + Per-phase Retry UI

## Test Setup
- **Auth**: Auto-guest via `localStorage.setItem('autosu_auth_v1', JSON.stringify({user, access_token, refresh_token}))`
- **Job creation**: Via API `/api/uploads/{id}/complete` with `model_name=pathumma, language=th, burn_in=true`
- **Test video**: 3-second synthetic 320x240 mp4 (no speech)
- **Browser**: Chromium (Playwright), headless, viewport 1400x900

## ✅ WebSocket Real-time Progress

| Check | Result |
|---|---|
| WebSocket connection opened | ✅ `wss://freesub.cutdee.com/ws/jobs/{id}?token=...` |
| Live badge appears | ✅ `🟢 Live` (title: "WebSocket connected — updates push instantly") |
| Idle badge after done | ✅ `⚫ Idle` (title: "No live updates") |
| WS frames received | ✅ 9 frames in 120s |
| First frame "ready" | ✅ Sent on connect |
| Progress frames | ✅ progress events with `pct`, `phase`, `msg` |
| Done frame | ✅ `type=done` triggers UI update |

## ✅ Per-phase Retry UI

| Check | Result |
|---|---|
| 🎙 Re-transcribe button | ✅ visible, text="🎙 Re-transcribe" |
| 🔥 Re-burn button | ✅ visible, text="🔥 Re-burn" |
| 🔄 Full re-run button | ✅ visible, text="🔄 Full re-run" |
| Element IDs (jd-retry-*) | ✅ all 3 found, all visible |
| Conditional disable | ✅ Re-burn disabled when no cues (correct) |

## 🐛 Behavior Notes

- **Re-burn disabled** when `j.cues` is empty (synthetic test video had no speech)
- **Single WS connection** (was 3-4 due to React StrictMode double-render, now fixed)
- **Auto-guest + token injection** works correctly

## Test Artifacts
- 15 screenshots in `/tmp/e2e_test/screenshots_v2/`
- Test script: `/tmp/e2e_test/test_e2e_v2.py`
