# ADR-004: Use Pathumma as Primary Thai ASR

## Status
Accepted

## Date
2026-08-05

## Context
Need to pick the best ASR model for Thai language. Options:

| Model | VRAM | Thai CER | Speed | Notes |
|---|---|---|---|---|
| Whisper large-v3 | 10 GB | 70%+ | 0.30x | Doesn't fit our 6 GB VRAM |
| Whisper medium | 5 GB | 72% | 0.35x | OK but no Thai specialization |
| Whisper small | 2 GB | 75% | 0.15x | Fast but less accurate |
| **Pathumma large-v3** | **2.3 GB** | **62.3%** | **0.27x** | Thai-specialized, fits budget |
| Typhoon | 5.5 GB | 62.7% | 0.27x | Thai-specialized but tokenizer bug |
| Biodatlab Thai | varies | similar | similar | HF community model |

**VRAM budget:** 6 GB RTX 3050 (shared with dubbing service ~1.9 GB, leaves ~4 GB for ASR)

**Benchmarked on 4 Thai videos** (results in PERFORMANCE.md).

## Decision
**Use Pathumma as primary Thai ASR**, fall back to Whisper for non-Thai.

## Consequences
### Positive
- **Best Thai accuracy** — 62.3% CER, 0 broken chars
- **Fits VRAM budget** — 2.3 GB (vs 10 GB for Whisper large)
- **Faster** — 1.5s load, 0.27x RTF
- **Thai-specialized** — better than Whisper for Thai
- **HF transformers-based** — easy to integrate, well-supported

### Negative
- **HF transformers dep** — larger than openai-whisper
- **Tokenizer missing** — uses openai/whisper-tiny as fallback
- **Thai only** — for English/other, use Whisper
- **Less community** — Pathumma is NECTEC, smaller than OpenAI

### Neutral
- Requires pythainlp for word tokenization
- 2.9 GB download (one-time)
- Pre-downloaded in `models/pathumma/`

## Alternatives Considered
### Whisper (any size)
- Pro: universal (multi-language), well-known
- Con: large-v3 doesn't fit 6 GB VRAM; medium/small worse for Thai
- Why rejected: worse accuracy AND doesn't fit budget

### Typhoon
- Pro: Thai-specialized, similar CER
- Con: known tokenizer bug (outputs U+FFFD for `ฟ`), 5.5 GB VRAM
- Why rejected: broken chars ruin output, larger

### Biodatlab Thai Whisper
- Pro: Thai-specialized, smaller variants
- Con: similar to Whisper, no clear advantage over Pathumma
- Why rejected: Pathumma wins on benchmark

## Notes
- See [PERFORMANCE.md](../PERFORMANCE.md) for full benchmark
- See [docs/RECIPES/add-model.md](../RECIPES/add-model.md) for how to add more models
- See [INCIDENTS.md](../INCIDENTS.md) for the "err=th" bug we hit during integration
