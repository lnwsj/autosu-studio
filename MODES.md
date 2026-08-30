# Engine Modes — AutoSu Studio

This document explains how the two user-facing engine modes (`accuracy` and
`speed`) work internally and what the user sees / doesn't see.

---

## 1. Overview

AutoSu Studio exposes a **mode selector** to the user. There are three modes:

| Mode        | Thai label | English label | Use case |
|-------------|------------|---------------|----------|
| `accuracy`  | แม่นยำ     | Accuracy      | Important videos where quality matters. |
| `speed`     | เร็ว       | Fast          | Drafts, long videos, quick turnaround. |
| `auto`      | อัตโนมัติ  | Auto          | Engine picks the best fit based on free VRAM. |

The user **never** sees or selects a specific AI model name. The mode is
mapped internally to one of several audio transcription backends plus an
optional AI polish step. This keeps the product surface area simple while
giving the engine freedom to swap backends in the future.

---

## 2. Internal mode → backend mapping

The mapping lives in `app/core/autosu_settings.py`:

```python
_MODE_TO_MODEL = {
    "accuracy": "pathumma",   # Thai-specialized large-v3 — best quality
    "speed":    "medium",     # Whisper medium — fast on 3 GB cards
    "auto":     "pathumma",   # default to best
}
```

| User mode   | Backend                       | VRAM   | Speed (23s audio) | Quality TH |
|-------------|-------------------------------|--------|-------------------|------------|
| `accuracy`  | accuracy-mode engine (Pathumma) | 2.3 GB | ~52 s             | ⭐⭐⭐⭐⭐ |
| `speed`     | fast-mode engine (medium)       | 2.1 GB | ~12 s             | ⭐⭐⭐⭐  |
| `auto`      | accuracy-mode + VRAM fallback   | varies | varies             | ⭐⭐⭐⭐⭐ |

The engine also runs an **AI polish** step before burning subtitles. It is
**always on** — there is no user-facing toggle. (See §5 for the engine's
internal AI polish path.)

When `auto` mode runs on a card with < 2.5 GB free VRAM, the engine
automatically falls back to the fast-mode engine (medium) instead of
erroring out. The user sees a single log line:

```
[AutoSu] requested engine needs ~2929 MB but only 2462 MB free;
auto-fallback to 'balanced' engine (~2089 MB)
```

No model/provider name appears in the log.

---

## 3. API surface (what the user can see)

### `GET /api/autosu/settings`

```json
{
  "settings": {
    "enabled": true,
    "mode": "accuracy",            ← user-facing mode
    "subtitle_template_id": "default",
    "language": "th",
    "position": "bottom",
    "position_percent": 88,
    "font_size": 42,
    "font_color": "#FFFFFF",
    "...": "...",
    "audio_polish": true            ← always true (engine-controlled)
  },
  "templates": [ ... ]
}
```

Notice: **no `model_name` field**, no AI provider name.

### `PUT /api/autosu/settings`

Body:
```json
{ "mode": "speed" }
```

Valid values: `accuracy`, `speed`, `auto`. Anything else is rejected.

### `GET /api/autosu/runtime`

```json
{
  "ffmpeg_path": "C:\\...\\ffmpeg.exe",
  "ffmpeg_ok": true,
  "cuda_available": true,
  "engine_mode": "accuracy",       ← current mode
  "engine_version": "0.1.0"
}
```

Notice: **no `model_loaded` field** exposing the backend name.

### `POST /api/preflight/warn`

Request:
```json
{
  "mode": "accuracy",
  "file_size_bytes": 50000000,
  "duration_sec": 27,
  "ai_spellfix": true
}
```

Response contains `"engine": { "mode": "...", "vram_mb": ... }` instead of
`"model": { "name": "...", "vram_mb": ... }`.

### `POST /api/jobs` (upload-complete)

```json
{
  "filename": "myvideo.mp4",
  "settings": {
    "subtitle_template_id": "yellow_pop",
    "mode": "accuracy",
    "language": "th"
  }
}
```

---

## 4. UI surface (wizard step 5)

Old wizard (Sprint 3): 7 model cards (`tiny`, `base`, `small`, `medium`,
`pathumma`, `large`) + AI spellfix toggle.

New wizard (Sprint 4): 3 mode cards (`แม่นยำ`, `เร็ว`, `อัตโนมัติ`) +
single note "AI polish is always applied automatically before burning."

Layout ([static/index.html](static/index.html)):

```html
<div class="mode-grid">
  <label class="mode-card mode-card-accuracy">
    <input type="radio" name="opt-mode-radio" value="accuracy" checked />
    <div class="mode-card-body">
      <div class="mode-icon">🎯</div>
      <div class="mode-name">แม่นยำ</div>
      <div class="mode-name-en">Accuracy</div>
      <div class="mode-meta">VRAM ~2.3 GB · best Thai accuracy · AI polish on</div>
      <div class="mode-desc">Best quality. Recommended for important videos.</div>
    </div>
  </label>
  <label class="mode-card mode-card-speed">
    <input type="radio" name="opt-mode-radio" value="speed" />
    ...
  </label>
  <label class="mode-card mode-card-auto">
    <input type="radio" name="opt-mode-radio" value="auto" />
    ...
  </label>
</div>
```

The hidden `<select id="opt-mode">` is kept for backend compatibility but
not visible. The radio-card UI is what the user sees and clicks.

---

## 5. Internal AI polish path

The engine always runs an AI polish step on the transcribed cues before
burning. The polish is **transparent to the user** — no toggle, no
indicator, no log line that names the underlying service.

**Where it lives:** [app/core/autosu_engine.py:1481](app/core/autosu_engine.py#L1481)
(`_apply_minimax_spellfix`).

**How it's invoked:** Inside `_extract_cues()`, after transcription, the
cues list is passed through `_apply_minimax_spellfix(cues, settings, log)`.

### 5.1 LLM details (internal — not user-facing)

| Property | Value |
|----------|-------|
| Model | MiniMax-M3 (latest M-series, 1M context, agentic reasoning) |
| Endpoint | `https://api.minimax.io/v1/chat/completions` |
| API style | OpenAI-compatible (also supports Anthropic via `MINIMAX_API_STYLE=anthropic`) |
| Capabilities used | Thai-language instruction following + JSON structured output |
| Batch size | 40 cues/request (configurable via `AUTOSU_MINIMAX_SPELLFIX_BATCH_SIZE`) |
| Temperature | 0.15 (low, for deterministic corrections) |
| Prompt caching | Enabled (`AUTOSU_MINIMAX_PROMPT_CACHE=true`) — system prompt cached (saves ~$0.14/M tokens) |
| Max tokens/cue batch | 4096 (`AUTOSU_MINIMAX_MAX_COMPLETION_TOKENS`) — must accommodate M3 reasoning budget |
| Retry policy | 3 retries with exponential backoff |
| Timeout | 60 s/request |

**Important:** M3 is a "thinking" model — it uses ~500-1500 reasoning_tokens
internally before producing the JSON output. With
`max_completion_tokens=1024`, reasoning consumes the entire budget and the
output is empty. The engine default is **4096** (set in `.env.example`).

### 5.2 Verified end-to-end (real M3 on GTX 1060 3GB)

Test: [real_polish_e2e.py](real_polish_e2e.py)

| Model | Raw CER | Polished CER | Improvement | Polish time |
|-------|--------:|-------------:|------------:|------------:|
| Pathumma (TH-specialized) | 0.0060 | 0.0060 | +0.0000 | 8.5s |
| Whisper medium | 0.0991 | **0.0060** | **+0.0931** | 13.7s |
| Whisper small | 0.2162 | 0.2162 | +0.0000 | 33.6s |

**Key finding:** With M3 polish, **`medium` reaches Pathumma quality**
(CER 0.006). The user's prediction was correct — AI spell-fix dramatically
closes the gap for medium (real-world typos like ทอดสอบ → ทดสอบ,
ประดิต → ประดิษฐ์, เดินชะพอ → โดยเฉพาะ). For severely corrupted `small`
output (gibberish), M3 can't recover — the input is too far from real Thai.

Token usage (per request):

| Field | Value |
|-------|-------|
| prompt_tokens | ~620 |
| completion_tokens | 1281-4096 (varies) |
| reasoning_tokens | 923-4095 (M3 spends most budget thinking) |
| prompt_tokens_details.cached_tokens | 128-512 (prompt cache hit) |

**Cost optimization tip:** batch 40 cues/request (the engine default) keeps
the cached system prompt amortized across many cues — first request pays
~500 prompt tokens, subsequent requests in the same session pay ~128
cached tokens.

### 5.2 API key — three ways to set it

| Priority | Source | Use case |
|----------|--------|---------|
| 1 (highest) | **Settings page UI field** "AI polish API key" | Per-user, stored in `data/autosu_settings.json` (encrypted at rest if `APP_AUTH_SECRET` is set) |
| 2 | `MINIMAX_API_KEY` env var in `.env` | Server-wide default; useful for unattended / headless deployments |
| 3 (lowest) | (none) | AI polish silently skipped; cues pass through uncorrected |

**How to get a key:** Sign up at <https://platform.minimax.io> → API keys →
Create a new secret key. The key format is `sk-...` (~51 chars).

**Settings UI** ([static/index.html](static/index.html) → Settings → AutoSu defaults):

```
┌─────────────────────────────────────────────┐
│ AI polish API key                           │
│ [sk-••••••••••••••••••••••••••••••] [Save]  │
│ Optional — leave blank to use system default │
│ ✅ AI polish API key is set                  │
└─────────────────────────────────────────────┘
```

The input is `type="password"` so the key never appears on screen. The
status line tells the user whether a key is currently configured. Empty
input on save = "keep current" (the key is never echoed back in any API
response — `audio_polish_api_key` is `exclude=True` in the Pydantic
schema).

**Engine behavior:**

| Condition | Action |
|-----------|--------|
| Settings has key | Engine uses it (per-job env override, see `app/workers/job_worker.py:336-348`). |
| `.env` has key | Engine uses it. |
| Both blank | Engine logs "AI polish skipped: no key set" (redacted) and cues pass through. |

**Log redaction** (see §6) ensures that even the failure path never leaks
the polish service name to the user.

---

## 6. Log redaction

All engine log output is passed through a redactor wrapper before reaching
the user-visible log buffer. The redactor ([app/core/autosu_engine.py:30-78](app/core/autosu_engine.py#L30))
replaces:

| Internal string                       | User-facing string               |
|---------------------------------------|----------------------------------|
| `Pathumma-whisper-th-large-v3`        | `accuracy-mode engine weights`   |
| `Pathumma (NECTEC)`                   | `accuracy-mode engine`           |
| `Pathumma`                            | `accuracy-mode engine`           |
| `Whisper large-v3`                    | (removed)                        |
| `MiniMax-M3`                          | `AI polish`                      |
| `minimax spell-fix` / `M3 spell-fix`  | `AI polish`                      |
| `MINIMAX_API_KEY`                     | `AI_POLISH_KEY`                  |
| `AUTOSU_MINIMAX_*`                    | `AUTOSU_AI_POLISH_*`             |
| `whisper model`                       | `audio engine`                   |
| `Pathumma model dir not found`        | `accuracy-mode engine dir not found` |

Additionally:
- `_pick_model_for_vram()` returns labels like `balanced` /
  `high-quality` / `lightweight` instead of `medium` / `pathumma`.
- Engine fallback messages say "auto-fallback to 'balanced' engine" not
  "auto-fallback to medium".

The redactor list is the single source of truth for the renaming. New
internal strings added to the engine should be added there.

---

## 7. Verified end-to-end

Test: [verify_modes_e2e.py](verify_modes_e2e.py).

```
PART 1: API responses — should NOT contain Pathumma/Whisper/M3/MiniMax
  settings                  [200] ✅ clean
  runtime                   [200] ✅ clean
  templates                 [200] ✅ clean
  put_speed                 [200] ✅ clean
  settings_after_speed      [200] ✅ clean

PART 2: Engine log output — should NOT contain internal names
  Mode: accuracy
    engine chose: model_name='medium', VRAM free=2462 MB
    note: requested engine needs ~2929 MB but only 2462 MB free;
          auto-fallback to 'balanced' engine (~2089 MB)
    ✅ clean
  Mode: speed
    ✅ clean
  Mode: auto
    ✅ clean

FINAL
✅ ALL CLEAN — no AI model/provider names leak anywhere.
```

The test asserts every API response + every engine log line is free of these
strings (case-insensitive):

```
Pathumma, Whisper, M3, MiniMax, minimax, huggingface,
spellfix, spell-fix, NECTEC, model_name
```

---

## 8. Files changed

### Backend
- [app/core/autosu_settings.py](app/core/autosu_settings.py) — added `mode`
  field, `_MODE_TO_MODEL` map, `from_dict()` mode resolution, fixed `to_dict()`
  for slots dataclass. Added `audio_polish_api_key` field.
- [app/core/autosu_engine.py](app/core/autosu_engine.py) — added
  `_INTERNAL_NAME_REPLACEMENTS` + `make_redacting_log()`, wraps `log` in
  `_extract_cues()` and `_extract_cues_pathumma()`, redacts VRAM-fallback
  note. Reads API key from env (still `MINIMAX_API_KEY` for backward compat).
- [app/models/autosu.py](app/models/autosu.py) — added `mode` field,
  `audio_polish` field (renamed from `ai_spellfix_before_burn`), excluded
  `model_name` from serialization. Renamed `model_loaded` → `engine_mode`
  in `AutoSuRuntime`. Added `audio_polish_api_key` write-only field.
- [app/services/autosu_service.py](app/services/autosu_service.py) —
  updated `_to_model()` and `get_runtime()` to use mode / engine_mode.
  Fixed slots-dataclass merge to use `to_dict()` instead of `__dict__`.
- [app/routers/preflight.py](app/routers/preflight.py) — renamed
  `WHISPER_VRAM_MB` → `ENGINE_VRAM_MB`, replaced model_name with mode
  in all warning messages and response payload.
- [app/routers/autosu.py](app/routers/autosu.py) — replaced "MINIMAX_API_KEY"
  log with "AI polish key".
- [app/workers/job_worker.py](app/workers/job_worker.py) — replaced
  "whisper" log strings with generic terms. Plumb `audio_polish_api_key`
  from per-user settings into `MINIMAX_API_KEY` env override before each
  job, restore after.

### Frontend
- [static/index.html](static/index.html) — replaced 7 model cards with 3
  mode cards (แม่นยำ / เร็ว / อัตโนมัติ), removed AI spellfix toggle.
- [static/i18n.js](static/i18n.js) — added `mode.*` keys (Thai + English),
  `settings.api_key_*` keys for the new API-key field.
- [static/app.js](static/app.js) — replaced `opt-model*` references with
  `opt-mode*` throughout; updated `collectSettings()`, `checkPreflight()`,
  `renderSummary()`, settings save, docs samples. Added `set-api-key`
  field (password input) to the settings page; on save, only sends the key
  to the server if the user typed something (blank = keep current).
- [static/app.css](static/app.css) — added `.mode-grid` and `.mode-card*`
  styles for the new picker cards, plus `.api-key-block` styles.

### Frontend
- [static/index.html](static/index.html) — replaced 7 model cards with 3
  mode cards (แม่นยำ / เร็ว / อัตโนมัติ), removed AI spellfix toggle.
- [static/i18n.js](static/i18n.js) — added `mode.*` keys (Thai + English),
  updated `wizard.step5_*`.
- [static/app.js](static/app.js) — replaced `opt-model*` references with
  `opt-mode*` throughout; updated `collectSettings()`, `checkPreflight()`,
  `renderSummary()`, settings save, docs samples.
- [static/app.css](static/app.css) — added `.mode-grid` and `.mode-card*`
  styles for the new picker cards.

### Test
- [verify_modes_e2e.py](verify_modes_e2e.py) — new E2E test that asserts
  no AI names leak into any API response or engine log.

---

## 9. Backward compatibility

- The `model_name` field still exists in the internal `AutoSuSettings`
  dataclass and in the engine code path. It's set by `from_dict()` based
  on the user's mode choice. It's simply **excluded from the Pydantic
  schema** so it never appears in API output.
- Existing settings files on disk (`data/autosu_settings.json`) that were
  saved with `ai_spellfix_before_burn` will load fine — old keys are
  ignored by `from_dict()`. The engine always sets `audio_polish=True`
  internally on load.
- The internal `_apply_minimax_spellfix()` function still uses the
  original env var names (`MINIMAX_API_KEY`, etc.) so the engine is
  unchanged from an integration standpoint — only the user-visible
  surface was cleaned up.
- **API key priority chain** (highest → lowest): per-user settings field
  → `MINIMAX_API_KEY` env var → silent skip. Existing deployments that
  set the env var continue to work without changes.
- **Key resolution flow** ([app/workers/job_worker.py:336-348](app/workers/job_worker.py#L336)):
  on each job, the worker checks `job_settings.audio_polish_api_key`,
  injects it as `MINIMAX_API_KEY` env override for the duration of the
  job, then restores the previous env value.

---

## 10. Future-proofing

The mode-based abstraction lets us:

1. **Swap backends without breaking clients.** If Pathumma becomes
   deprecated, just point `_MODE_TO_MODEL["accuracy"]` at a new model.
   Clients continue to see `mode=accuracy`.
2. **Add new modes** without changing the API shape. E.g. a `lite` mode
   for extremely low-VRAM cards: add `"lite": "tiny"` to the map +
   a new card in the UI.
3. **A/B test different engines** per user segment by changing the
   map. No client changes required.

The Pydantic `model_name: Field(exclude=True)` is the contract that
guarantees no backend identifier ever leaks into a response.