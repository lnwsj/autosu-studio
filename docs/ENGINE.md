# ⚙️ Subtitle Engine — Internal Walkthrough

> **Audience:** Engineers working on `app/core/autosu_engine.py` (2,107 LoC) and the surrounding pipeline.
> **Last updated:** 2026-08-05
> **Prerequisite reading:** [ARCHITECTURE.md](../../ARCHITECTURE.md) (high-level), [THAI_ASR.md](THAI_ASR.md) (Thai-specific behavior), [WEBHOOKS.md](WEBHOOKS.md) (job lifecycle events).

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Entry point: `run_autosu_on_outputs`](#entry-point-run_autosu_on_outputs)
3. [Stage 1 — Transcribe (`_extract_cues`)](#stage-1--transcribe-_extract_cues)
4. [Stage 2 — AI Spellfix (`_apply_minimax_spellfix`)](#stage-2--ai-spellfix-_apply_minimax_spellfix)
5. [Stage 3 — SRT write (`_write_srt`)](#stage-3--srt-write-_write_srt)
6. [Stage 4 — ASS write (`_write_ass`)](#stage-4--ass-write-_write_ass)
7. [Stage 5 — Burn (`_run_ffmpeg_burn`)](#stage-5--burn-_run_ffmpeg_burn)
8. [Encoder chain resolution](#encoder-chain-resolution)
9. [Whisper model cache](#whisper-model-cache)
10. [Template resolution (`random_mix`)](#template-resolution-random_mix)
11. [Cancel + cleanup contract](#cancel--cleanup-contract)
12. [Sidecar artifacts](#sidecar-artifacts)
13. [Failure modes](#failure-modes)

---

## Overview

The engine takes **N input videos** and produces **N burned videos with subtitles**. For each input it runs five stages in sequence:

```
┌──────────────┐    ┌──────────────┐    ┌─────────┐    ┌──────────┐    ┌──────────────┐
│  Transcribe  │ →  │  AI Spellfix │ →  │ SRT     │ →  │ ASS +    │ →  │ ffmpeg Burn  │
│  (Whisper /  │    │  (M3 batched │    │ (timing │    │ template │    │ (encoder     │
│  Pathumma)   │    │   JSON-only) │    │  only)  │    │  style)  │    │  chain)      │
└──────────────┘    └──────────────┘    └─────────┘    └──────────┘    └──────────────┘
     cues:                  cues:              *.srt        *.ass         *.mp4
   [(t0,t1,text)]      [(t0,t1,corrected)]
```

Output dir layout per job (`run_autosu_on_outputs:2011-2013`):

```
<output_root>/
└── withsub/
    ├── name.autosu.srt
    ├── name.autosu.ass
    └── name.autosu.mp4
```

All three files are returned in the `outputs` list so users can re-burn, export SRT/VTT, or download the ASS for further editing.

---

## Entry point: `run_autosu_on_outputs`

Signature: `app/core/autosu_engine.py:1971`

```python
def run_autosu_on_outputs(
    output_paths: list[str],                # input MP4s (one job = one path in practice)
    settings: AutoSuSettings,               # dataclass — see app/core/autosu_settings.py
    *,
    output_root: str | Path | None = None,  # where withsub/ goes
    log_cb: LogCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> dict[str, Any]:
    ...
```

**Returns:**

```python
{
    "attempted": int,
    "succeeded": int,
    "failed": int,
    "outputs": list[str],            # all produced files (.mp4 + .ass + .srt sidecars)
    "items": list[dict],             # per-input result (ok, error, used_encoder, template info)
    "errors": list[str],
    "initial_encoder": str,
    "used_encoder": str,             # "libx264" | "h264_nvenc" | "mixed(...)"
    "encoder_fallback_used": bool,
    "whisper_cache": dict,           # snapshot of model cache state at end
}
```

Called from `app/workers/job_worker.py:337` after the worker claims a pending job.

---

## Stage 1 — Transcribe (`_extract_cues`)

`app/core/autosu_engine.py:1572`

Branch on `settings.model_name`:

```
                    ┌─ "pathumma" → _extract_cues_pathumma (HF transformers)
_extract_cues() ────┤
                    └─ tiny|base|small|medium|large → whisper.load_model (openai-whisper)
```

### openai-whisper branch (`_extract_cues:1572`)

1. Load model via `_get_whisper_model_cached` (LRU cache, idle-unload).
2. `model.transcribe(..., word_timestamps=True, fp16=True, verbose=False)`.
3. Decide cue granularity:
   - **Word mode** (non-Thai): wrap `_wrap_words` or `_wrap_words_karaoke` per segment.
   - **Segment mode** (Thai, `language=="th"` or detected `th*`): chunk with `_thai_segment_chunks` (pythainlp newmm) and split timing via `_timed_split_segment`.
4. GPU required — raises if `torch.cuda.is_available() == False`.

### Pathumma branch (`_extract_cues_pathumma:1451`)

1. Verify `pathumma_models_dir` exists (HF snapshot path).
2. Load `(model, processor)` via `_get_pathumma_model_cached`.
3. `_pathumma_transcribe:395` — converts non-WAV to 16kHz mono via ffmpeg, then runs HF generate with forced decoder prompt `<|startoftranscript|> <|th|> <|transcribe|> <|notimestamps|>`.
4. **Always segment-level** (Pathumma doesn't return word_timestamps via this path).
5. **Cue grouping**: Pathumma tokens are 1–3 chars each, flicker too fast. Group every `max_words_per_line` chunks into one cue with `min_cue_dur ≥ 0.5s` padding.

### Returns

`tuple[list[(start, end, text)], error_str]` — empty cues + non-empty error means failure.

---

## Stage 2 — AI Spellfix (`_apply_minimax_spellfix`)

`app/core/autosu_engine.py:1423`

Skipped if any of:
- `ai_spellfix_before_burn == False`
- `AUTOSU_MINIMAX_SPELLFIX_ENABLED=0`
- `MINIMAX_API_KEY` is empty

Otherwise batches cues (`AUTOSU_MINIMAX_SPELLFIX_BATCH_SIZE`, default 40) and calls `_minimax_spellfix_batch` for each:

`_minimax_spellfix_batch:1174`:

1. Build payload: `{"language_hint": ..., "rules": [...], "lines": [{"id":1,"text":"..."}, ...]}`.
2. System prompt demands strict JSON: `{"lines":[{"id":1,"text":"..."}]}` — no markdown, no <think> blocks.
3. POST to either:
   - `{base_url}/v1/chat/completions` (style=`openai`, default)
   - `{base_url}/anthropic/v1/messages` (style=`anthropic`)
4. Retry policy:
   - Retry on HTTP `429, 500, 502, 503, 504` and `httpx.TimeoutException` / `httpx.NetworkError`.
   - Exponential backoff: `delay = retry_base_delay * 2^attempt` (default base 0.8s, max 3 retries).
5. Parse response via `_extract_minimax_content` + `_parse_minimax_spellfix_content:1144`:
   - Strip `` (closed + unclosed via regex).
   - Extract JSON object/array boundaries.
   - Validate that **every input id has exactly one output** — fail-closed if mismatch.
6. On parse failure: keep originals (`log: "minimax spell-fix parse failed, keep original text"`).

If `use_cache=true`, the system prompt is wrapped in `cache_control: {type: ephemeral}` blocks for M3 prompt caching ($0.14/M read).

---

## Stage 3 — SRT write (`_write_srt`)

`app/core/autosu_engine.py:1717`

Just serializes cues to SRT format — **no styling**, just timing + text.

```srt
1
00:00:00,500 --> 00:00:02,500
สวัสดีครับ

2
00:00:03,000 --> 00:00:05,000
Hello
```

`_sec_to_srt:579` converts seconds → `HH:MM:SS,mmm`.

---

## Stage 4 — ASS write (`_write_ass`)

`app/core/autosu_engine.py:1760` — this is where styling happens.

Steps:

1. **Probe video size** (`_ffprobe_video_size:1711`) — defaults to 1080×1920 if probe fails.
2. **Apply template style** via `_subtitle_template_style:694` (see [Template resolution](#template-resolution-random_mix) below). Template overrides all per-job colors if a non-default template is selected.
3. **Compute position**: `y = round((position_percent/100) * height)`, clamped to `[5%, 95%]`.
4. **Build ASS `[V4+ Styles]` block** with primary/secondary/outline/back colors in `&HAABBGGRR&` format (alpha + BGR — note: not RGB!).
5. **Add ASS header comments** for debugging template resolution:
   ```ass
   ; AutoSuTemplateRequested: yellow_pop
   ; AutoSuTemplateResolved: yellow_pop
   ; AutoSuTemplateRandomized: false
   ; AutoSuTemplateRandomSeed: a1b2c3d4e5f6
   ```
6. **Write Dialogue events** with `{\an5\pos(x,y)}` override (centered horizontal, vertical from step 3).
7. **Detect karaoke text** via `_is_ass_raw_text` (`__AUTOSU_ASS_RAW__:` prefix) — these contain embedded `{\kf<duration_cs>}` tags and are passed through verbatim.

### Legacy fallback path: `_build_subtitles_filter:1867`

If `_write_ass` raises (rare — usually font path issues), fall back to building an ffmpeg `subtitles=...:force_style='...'` filter directly. Less flexible (no `random_mix` jitter) but works without writing the .ass file.

---

## Stage 5 — Burn (`_run_ffmpeg_burn`)

`app/core/autosu_engine.py:1900`

For each encoder in `encoder_chain`:

1. Build command:
   ```bash
   ffmpeg -y -i input.mp4 \
     -vf "subtitles='/path/to/file.autosu.ass':fontsdir='/path/to/fonts'" \
     <encoder args> \
     -c:a copy \
     output.mp4
   ```
2. Audio is **stream-copied** (`-c:a copy`) — no re-encode, no quality loss.
3. Run via `_run_ffmpeg_cmd` with `cancel_check` polled every 0.5s.
4. On failure (non-zero exit, not cancelled):
   - If more encoders in chain → log warning, try next.
   - If last encoder → return `(False, last_1200_chars_of_stderr, ...)`.

Returns: `(ok: bool, error: str, used_encoder: str, fallback_used: bool, template_info: dict)`.

---

## Encoder chain resolution

`_resolve_autosu_encoder_chain:536`

```python
forced = env("APP_FORCE_VIDEO_ENCODER") or "h264_nvenc"
chain = [enc for enc in [forced, "libx264"] if _ffmpeg_supports_encoder(ffmpeg_exe, enc)]
if not chain: chain = ["libx264"]
```

`_ffmpeg_supports_encoder:509` runs `ffmpeg -hide_banner -encoders` once and caches the result per `(exe, encoder)` pair in `_ENCODER_SUPPORT_CACHE`. So `h264_nvenc` will be tried first on GPU boxes, then `libx264` as fallback on any machine.

`_build_video_encode_args:551` returns per-encoder settings:

| Encoder | Args |
|---|---|
| `h264_nvenc` | `-c:v h264_nvenc -preset p4 -cq 19 -b:v 0` |
| `libx264`    | `-c:v libx264 -preset medium -crf 18` |

---

## Whisper model cache

State: `_WHISPER_MODEL_CACHE: dict[str, tuple[model, last_used_monotonic]]` at `autosu_engine.py:138`.

Key format: `f"{model_name}@{device}"` (e.g. `"large@cuda"`).

Three knobs (all env-driven, see [ENV_REFERENCE.md](ENV_REFERENCE.md)):

| Env var | Default | Effect |
|---|---|---|
| `APP_WHISPER_CACHE_MAX_MODELS` | 2 | Hard cap — old keys get evicted on next load (default 2 per `app/config.py:whisper_cache_max_models`, not 1 as this table previously stated). |
| `APP_WHISPER_IDLE_UNLOAD_SEC` | 300 | Sweep unloads models idle ≥ N seconds |
| `APP_WHISPER_UNLOAD_AFTER_RUN` | 1 | After `run_autosu_on_outputs` returns, release ALL cached models |

Sweep is triggered lazily on the next `_get_whisper_model_cached` call, gated by `APP_WHISPER_SWEEP_INTERVAL_SEC` (default 30s) to avoid overhead.

`_whisper_release_cached_models:177` does:
1. `model.cpu()` (move to CPU before delete so GPU buffer frees).
2. `del model`.
3. `gc.collect()`.
4. `torch.cuda.empty_cache()` + `torch.cuda.ipc_collect()`.

> ⚠️ **Note:** Pathumma has a separate cache `_PATHUMMA_MODEL_CACHE:334` but **does NOT have idle-unload**. Pathumma is ~2.3GB VRAM; if you switch models frequently, manually call `autosu_release_all()` from the worker.

`autosu_release_all:220` is the public hook called by the worker after every job (`job_worker.py:115`).

---

## Template resolution (`random_mix`)

`_subtitle_template_style:694` returns a `dict[str, Any]` with both `_*` metadata keys and ASS style overrides.

For the `random_mix` template id (`AUTOSU_RANDOM_TEMPLATE_ID`):

1. Seed = `int(SHA-256("{settings_template}|{time_ns}|{filename}|{mtime_ns}|{size}")[:16], 16)` (`_random_template_seed:679`).
2. Pick a base template from `AUTOSU_FIXED_SUBTITLE_TEMPLATE_IDS` (all 20 non-random templates).
3. With 45% probability, swap palette to one of 6 hardcoded tuples.
4. Jitter font size / outline / shadow / spacing / scale_x within sensible bounds.
5. 12% chance of italic.

The seed is logged in the ASS file as a comment (`AutoSuTemplateRandomSeed: ...`), so two runs on the same file with the same settings produce the same random template — useful for debugging.

---

## Cancel + cleanup contract

The worker passes `cancel_check=lambda: job.status == "cancelled"` (`job_worker.py:330`). Two enforcement points:

1. **Between inputs**: `run_autosu_on_outputs:1996` — checks at top of each input loop.
2. **During ffmpeg burn**: `_run_ffmpeg_cmd:298` polls `cancel_check` every 0.5s; on cancel, sends `SIGKILL` to the ffmpeg process tree via `_kill_process_tree:208` and returns within 10s.

After every job the worker **always** runs (in `finally:` block, `job_worker.py:108-126`):

1. `_kill_stray_ffmpeg(job_id)` — Linux only, kills orphan ffmpegs whose parent is **not** us. On Windows it's a no-op.
2. `autosu_release_all()` — releases all Whisper/Pathumma from VRAM.
3. Logs `[mem] post-job cleanup` with `ram_used/vram_used` snapshot.

Startup also calls `recover_stale_jobs(stale_minutes=30)` (`job_worker.py:391`) which marks any `running` job whose `started_at` is empty or >30min old as `error` — protects against crashes that leave the DB inconsistent.

---

## Sidecar artifacts

Per input video, **three** files land in `output_root/withsub/`:

| File | Purpose | Consumed by |
|---|---|---|
| `*.autosu.mp4` | The burned video (the product) | UI video player, `/api/jobs/{id}/download` |
| `*.autosu.ass` | Styled subtitle file | `/api/jobs/{id}/cues` editor (cue editing writes this back, then re-burns) |
| `*.autosu.srt` | Plain timing+text | `/api/jobs/{id}/export.srt`, `/api/jobs/{id}/export.vtt` |

`run_autosu_on_outputs:2067-2072` includes the `.ass` and `.srt` sidecars in the returned `outputs` list (checking existence first). This is how users can download individual files via the API.

---

## Failure modes

| Stage | Failure | Engine behavior |
|---|---|---|
| Transcribe | Model not loaded / torch missing | `cues=[], err="python-torch not available: ..."` → job marked error |
| Transcribe | Pathumma dir missing | Returns dir path in error message with download instruction |
| Transcribe | No segments produced | `cues=[], err="whisper produced no segments"` (or `speech check failed`) |
| Spellfix | M3 returns malformed JSON | **Keep originals**, log parse failure, continue |
| Spellfix | Network down | Retry → final fail → **keep originals** (graceful) |
| ASS write | Font path invalid | `_write_ass` raises → falls back to legacy `force_style` filter |
| Burn | ffmpeg fails on first encoder | Try next in chain; on last fail, return stderr (last 1200 chars) |
| Burn | Process killed mid-encode | `cancel_check` returns True → kill tree, partial output deleted by worker |

The engine **never raises** — it returns a structured `errors` list. The worker decides whether to mark the job as `error` or `done` based on `len(outputs) == 0` (`job_worker.py:359`).
