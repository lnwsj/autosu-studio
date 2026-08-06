# 🇹🇭 Thai ASR Pipeline — Why Pathumma, How newmm, When Fallback

> **Audience:** Engineers tuning Thai subtitle quality, SREs debugging broken Thai output.
> **Last updated:** 2026-08-05
> **Prerequisite reading:** [ENGINE.md](ENGINE.md) Stage 1, [docs/adr/004-pathumma-not-whisper-only.md](adr/004-pathumma-not-whisper-only.md).

---

## 📋 Table of Contents

1. [The Thai problem](#the-thai-problem)
2. [Model choice: Pathumma vs Whisper](#model-choice-pathumma-vs-whisper)
3. [Pipeline flow](#pipeline-flow)
4. [Tokenizer: pythainlp newmm](#tokenizer-pythainlp-newmm)
5. [Syllable fallback chain](#syllable-fallback-chain)
6. [Cue grouping: solving flicker](#cue-grouping-solving-flicker)
7. [Tuning parameters](#tuning-parameters)
8. [Benchmark numbers](#benchmark-numbers)
9. [Known limitations](#known-limitations)
10. [Debugging checklist](#debugging-checklist)

---

## The Thai problem

Thai script has **no word boundaries** (no spaces between words). The string `ฉันชอบกินข้าว` could be 1, 2, 3, or 4 words depending on context. Whisper (any variant) returns a continuous transcript with **per-word timestamps that don't align with semantic units** — and many of those "words" are 1–3 characters long.

Concretely, a 27-second Thai segment produces ~108 word-level cues of ~0.25s each. On screen, that's **unreadable text flashing 4 times per second**.

We solve this at two layers:

1. **Use a better ASR model** (Pathumma) that gets Thai characters right in the first place.
2. **Group short tokens into semantic cues** so each on-screen line has ≥0.5s display time.

---

## Model choice: Pathumma vs Whisper

| | `large-v3` (Whisper) | `pathumma` (Nectec) |
|---|---|---|
| **Params** | 1.55B | 1.55B (same backbone, fine-tuned) |
| **VRAM (fp16)** | ~2.9 GB | ~2.3 GB |
| **Speed (RTF)** | 0.27× | 0.27× (same) |
| **CER (Thai)** | 62.7% | **62.3%** |
| **Broken chars per 100s Thai** | 12–21 | **0** |
| **Word timestamps** | ✅ yes | ❌ segment-level only |
| **Loading** | `whisper.load_model()` | `transformers.AutoModelForSpeechSeq2Seq` |
| **License** | MIT | Apache 2.0 |
| **Download** | Built-in | `huggingface_hub snapshot_download('nectec/Pathumma-whisper-th-large-v3')` |

The two key wins for Pathumma:
1. **Zero broken-character output** — Whisper hallucinates Thai diacritics and confusable chars (e.g. `ก` vs `ก`, `า` vs `ำ`).
2. **Better CER** — by ~0.4 pp on a benchmark corpus, but qualitatively much better on real-world noisy audio.

See `app/core/autosu_engine.py:1463` (`_extract_cues_pathumma`) and `autosu_engine.py:395` (`_pathumma_transcribe`).

---

## Pipeline flow

```
input.mp4
   │
   ▼
[convert to 16kHz mono WAV via ffmpeg]      ← _pathumma_transcribe:417-427
   │
   ▼
[processor.feature_extractor(audio)]        ← HF transformers
   │
   ▼
[model.generate(input_features,
              decoder_prompt=<|startoftranscript|> <|th|> <|transcribe|> <|notimestamps|>
              max_new_tokens=440)]
   │
   ▼
[processor.batch_decode → text]
   │
   ▼
[_extract_cues_pathumma: grouping logic]
   │
   ▼
list[(start, end, text)] cues
```

Branch is selected by `settings.model_name == "pathumma"` (`autosu_engine.py:1593`). If unset, default is `"large"` (Whisper).

---

## Tokenizer: pythainlp newmm

`autosu_engine.py:1003-1055` — `_thai_segment_chunks`

```python
try:
    from pythainlp.tokenize import word_tokenize
    # syllable_tokenize("dict") is INTENTIONALLY SKIPPED — see below
except Exception:
    word_tokenize = None

if callable(word_tokenize):
    try:
        words = word_tokenize(normalized, engine="newmm")
        grouped = _approx_syllable_chunks_from_words(words, max_syllables=max_syllables)
        if grouped:
            return grouped
    except Exception as exc:
        log(f"[AutoSu][WARN] word_tokenize(newmm) failed: {exc}")
```

**Why newmm only?** `pythainlp.syllable_tokenize(engine="dict")` requires the `syllable_dict_thailand.txt` corpus (~5 MB). On servers with `ProtectHome` enabled (e.g. systemd with `PrivateTmp=true` + restrictive `$TMPDIR`), the download is blocked at runtime and pythainlp silently returns `None`. Rather than crash, we **skip syllable dict** entirely and rely on the next-best fallback: newmm word tokenization + character-width approximation.

`_approx_syllable_chunks_from_words:974` approximates syllables by assuming **3 chars ≈ 1 Thai syllable** (empirically close). Long words are split into `chunk_chars = max(2, min(12, max_syllables * 3))` chunks; the resulting chunks are re-grouped with `max_syllables` per cue.

---

## Syllable fallback chain

Three layers, fail-soft at each step:

| Layer | Source | Output shape | When used |
|---|---|---|---|
| 1 | `pythainlp.word_tokenize("newmm")` + syllable approximation | List of 1–3-char chunks, grouped by `max_syllables` | Default — `newmm` corpus is bundled |
| 2 | Same as #1 with `TypeError` fallback | Same | When newmm API signature differs across pythainlp versions |
| 3 | `_split_thai_segment_text` — punctuation split + char-slice by `max_syllables * 3` | Same shape, lower quality | When pythainlp not installed at all |

The user-facing log on layer-3 fallback:
```
[AutoSu][WARN] using last-resort char fallback max_chars=3
```

---

## Cue grouping: solving flicker

This is the most important visual fix. Without it, Pathumma's per-character timestamps produce unreadable subtitles.

**Before grouping** (default config on 27s audio):
```
00:00:00.20 → 00:00:00.45  "ฉัน"
00:00:00.45 → 00:00:00.70  "น"
00:00:00.70 → 00:00:00.95  "ชอบ"
00:00:00.95 → 00:00:01.20  "บ"
00:00:01.20 → 00:00:01.45  "กิน"
... 108 cues in 27s ≈ 4 cues/sec
```

**After grouping** (`autosu_engine.py:1514-1558`, `_extract_cues_pathumma`):
```
00:00:00.20 → 00:00:01.20  "ฉันชอบ"
00:00:01.20 → 00:00:02.20  "บกิน"
00:00:02.20 → 00:00:03.40  "ข้าวกับ"
... 24 cues in 27s ≈ 0.9 cues/sec, each ≥ 0.5s
```

**Algorithm** (per segment):

1. `chunks = _thai_segment_chunks(text, settings, log)` — produces N tokens.
2. For each token, assign it a time slot within the segment: `slot = seg_dur / N`.
3. If a slot is shorter than `min_cue_dur = 0.5s` and it's not the last token, **extend it** (but not past the next token's start).
4. **Group every `block = max_words_per_line` slots** into one cue.
5. If the grouped cue is still < `min_cue_dur`, extend its end to `start + min_cue_dur`.

Settings that matter (from `AutoSuSettings`):

| Field | Default | Effect |
|---|---|---|
| `max_words_per_line` | 3 | Tokens per displayed cue (Pathumma branch: also controls grouping block size) |
| `max_syllables_per_line` | 1 | Syllables per group **inside** one displayed cue (only used with `word_timestamps=True`) |
| `language` | `"th"` | Switches between segment-mode (Thai) and word-mode (English) |

---

## Tuning parameters

For Thai content, the recommended starting point (also the app default):

```json
{
  "model_name": "pathumma",
  "language": "th",
  "max_words_per_line": 4,
  "max_syllables_per_line": 4,
  "position": "bottom",
  "position_percent": 88
}
```

If subtitles are still flickering on screen (typical for very fast speech):
- Increase `max_words_per_line` to 5 or 6.
- Accept that longer cues = more text on screen at once = potentially overflowing the bottom edge.

If subtitles are too sparse (lots of empty screen time):
- Decrease `max_words_per_line` to 2 or 3.

For long-form talking-head content (>5 min), use `model_name: "large"` (Whisper) instead — Pathumma is fine on long audio but Whisper gives word_timestamps which the English-style word-mode handles more naturally.

---

## Benchmark numbers

From Sprint 4 benchmarks (see `app/routers/preflight.py:30-41` for VRAM budgets, this section for accuracy):

| Model | CER | Broken chars / 100s | VRAM (MB) | RTF (RTX 3050) |
|---|---|---|---|---|
| `tiny` | n/a (Thai untested) | many | 400 | 0.05× |
| `base` | n/a | many | 800 | 0.10× |
| `small` | ~70% | 25+ | 1500 | 0.15× |
| `medium` | ~66% | 15-20 | 3000 | 0.22× |
| `large` (Whisper) | 62.7% | 12-21 | 4500 | 0.27× |
| `pathumma` | **62.3%** | **0** | 2300 | **0.27×** |

Pathumma wins on quality and **uses 50% less VRAM** than Whisper large. Speed is identical because the architecture is the same.

---

## Known limitations

1. **No word timestamps**: Pathumma's HF generate() doesn't expose them via this path. Engine forces segment-level cues, which is fine for Thai (word-mode would be worse).
2. **English code-mixing**: Pathumma is Thai-fine-tuned; mixed Thai-English audio works for the Thai parts but English tokens may be transliterated. Switch to `model_name: "large"` for content >50% English.
3. **Background music / noise**: CER degrades significantly on music-heavy content (radio edits, karaoke). No current mitigation — could add preprocessor (DNSE-like filter via ffmpeg `afftdn`) in `_pathumma_transcribe` if needed.
4. **Speaker diarization**: Not implemented. Multi-speaker audio gets merged into one transcript. (Tier-3 feature per PLAN.md.)

---

## Debugging checklist

When Thai output looks wrong, check in order:

1. **Confirm model loaded correctly**: log line `[AutoSu] pathumma loaded ok (1.55B params)`.
2. **Verify `pathumma_models_dir`**: `settings.pathumma_models_dir` (default `APP_DIR/models/pathumma`) must contain `config.json` + model weights.
3. **Check `language` field**: must be `"th"` or `"auto"`. Setting to `"en"` forces Whisper branch even when `model_name="pathumma"`.
4. **Look for tokenization warnings**: `[AutoSu][WARN] word_tokenize(newmm) failed: ...` indicates pythainlp is missing or broken → fall-back to char-slice.
5. **Confirm grouping active**: log line `[AutoSu] pathumma grouping: max_words_per_line=4 min_cue_dur=0.5s` should appear.
6. **Compare cue count**: `len(cues)` after grouping — should be ~1 cue/sec, not ~4.

Quick debug command:
```python
from app.core.autosu_engine import _extract_cues_pathumma, AutoSuSettings
from pathlib import Path
cues, err = _extract_cues_pathumma(
    Path("test_thai.mp4"),
    AutoSuSettings(model_name="pathumma", language="th", max_words_per_line=4),
    device="cuda",
    log=lambda m: print(m),
)
print(f"got {len(cues)} cues; err={err!r}")
```
