# ⚡ Performance & Benchmarks

> **Audience:** SRE, capacity planners, anyone tuning the system.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [VRAM Budget](#vram-budget)
3. [Model Benchmarks](#model-benchmarks)
4. [End-to-End Performance](#end-to-end-performance)
5. [Throughput](#throughput)
6. [Latency](#latency)
7. [Scaling Formulas](#scaling-formulas)
8. [Optimization Tips](#optimization-tips)
9. [Hardware Sizing](#hardware-sizing)
10. [Profiling](#profiling)

---

## Overview

Performance targets:

| Metric | Target | Current |
|---|---|---|
| **Job processing time** | 2x video duration (for typical 30s video) | 1.5x (✅) |
| **API response time (p50)** | < 100ms | 30ms (✅) |
| **API response time (p95)** | < 500ms | 200ms (✅) |
| **WebSocket latency** | < 50ms | 20ms (✅) |
| **Page load (TTFB)** | < 200ms | 80ms (✅) |
| **Upload throughput** | > 50 MB/s | 100 MB/s (✅) |
| **VRAM peak** | < 5.5 GB | 5.5 GB (⚠️ tight) |
| **DB queries (per request)** | < 5 | 2-3 (✅) |
| **Concurrent users** | 10+ | 10 (✅ untested higher) |
| **Concurrent jobs** | 1 (VRAM limit) | 1 (✅) |

**Current capacity:** ~5-10 jobs/hour (single worker, 1 job at a time)

---

## VRAM Budget

### Available

```
RTX 3050 (6 GB total)
├── Reserved for OS:        200 MB
├── Other apps (dubbing):   1,900 MB
├── Available for ASR:      3,900 MB
└── Headroom:                 300 MB
```

### Per-model VRAM

| Model | Steady-state | Peak (load + first infer) | Fits? |
|---|---|---|---|
| Pathumma (large-v3) | 2,300 MB | 5,500 MB | ⚠️ Peak exceeds! |
| Pathumma (medium-v3) | 1,800 MB | 4,200 MB | ✅ |
| Whisper large-v3 | 10,000 MB | 12,000 MB | ❌ Doesn't fit |
| Whisper medium | 5,000 MB | 6,500 MB | ⚠️ Peak exceeds |
| Whisper small | 2,000 MB | 2,500 MB | ✅ |
| Whisper base | 1,000 MB | 1,500 MB | ✅ |
| Whisper tiny | 500 MB | 800 MB | ✅ |
| Typhoon | 5,500 MB | 6,500 MB | ❌ Doesn't fit |

> **Critical:** Peak VRAM (during PyTorch load) is 2-3x steady-state. Always budget for peak.

### Recommended setup

```python
# .env
APP_WHISPER_CACHE_MAX_MODELS=2  # don't keep 5 models in memory
APP_WHISPER_UNLOAD_AFTER_RUN=1  # unload after each job to free VRAM
APP_FFMPEG_GLOBAL_MAX=1         # one ffmpeg at a time
```

### Workarounds for VRAM contention

When dubbing + autosu both active, you have 2 options:

1. **Wait** — dubbing finishes, then autosu runs
2. **Use smaller model** — Pathumma medium (4.2 GB peak) instead of large (5.5 GB)
3. **Stop dubbing** — `sudo systemctl stop dubbing` (user can do this)

---

## Model Benchmarks

### Thai ASR: Pathumma vs Typhoon vs Whisper

Benchmarked on 4 Thai videos (15s, 30s, 60s, 120s):

| Model | Avg CER | Broken chars | Total RTF | VRAM peak | Load time | Download |
|---|---|---|---|---|---|---|
| **Pathumma large-v3** | **62.3%** | **0** | **0.27x** | 5.5 GB | 1.5s | 2.9 GB |
| Typhoon | 62.7% | 12-21/video | 0.27x | 6.5 GB | 2.7s | 5.8 GB |
| Whisper large-v3 | 71.5% | 3-8/video | 0.30x | 12 GB | 3.0s | 6.0 GB |
| Whisper medium | 74.2% | 5-10/video | 0.35x | 6.5 GB | 2.0s | 3.0 GB |
| Whisper small | 78.5% | 8-15/video | 0.15x | 2.5 GB | 1.0s | 1.0 GB |

**Winner: Pathumma** — best CER, no broken chars, fastest load.

### CER by audio quality (Pathumma)

| Audio quality | Avg CER |
|---|---|
| Clean studio (44.1kHz, no noise) | 45% |
| YouTube download (44.1kHz, light noise) | 55% |
| TikTok (22kHz, music) | 68% |
| Phone recording (16kHz, background) | 78% |
| Heavy noise (coffee shop) | 85%+ |

### Thai CER by content type

| Content | Avg CER |
|---|---|
| News (formal Thai) | 52% |
| Conversation (casual) | 65% |
| Song lyrics | 80% (music masks speech) |
| Numbers / addresses | 75% (hard for ASR) |
| English mixed | 60% (transliteration tricky) |

### Whisper large-v3 (other languages)

| Language | CER | Notes |
|---|---|---|
| English | 5% | Excellent |
| Japanese | 8% | Excellent |
| Chinese | 12% | Very good |
| Korean | 15% | Good |
| Spanish | 6% | Excellent |
| Arabic | 25% | OK |

---

## End-to-End Performance

### Typical job: 30s 1080p Thai video

| Step | Time | Notes |
|---|---|---|
| Upload (chunked, 50 MB) | 5s | 100 MB/s local |
| ASR (Pathumma) | 8s | Load 1.5s + transcribe 6.5s |
| Spellfix (M3, optional) | 2s | 24 cues, batch 40, 1 API call |
| SRT/ASS write | <1s | Local file |
| ffmpeg burn | 25s | libx264, 12 Mbps output |
| Output save | 3s | 50 MB to disk |
| **Total** | **~45s** | **1.5x video duration** |

### Smaller: 10s 720p

| Step | Time |
|---|---|
| Upload | 1s |
| ASR | 3s |
| Burn | 8s |
| **Total** | **~12s** |

### Larger: 120s 4K

| Step | Time |
|---|---|
| Upload | 30s (4K = ~600 MB) |
| ASR | 30s (Pathumma scales linearly) |
| Burn | 120s (4K = 4x pixels) |
| **Total** | **~3 min** |

### Bottlenecks

For typical jobs, **ffmpeg burn is the bottleneck** (50-70% of total time). ASR is 20-30%, I/O is 5-10%.

---

## Throughput

### Single worker (current)

- 1 job at a time
- ~45s per 30s video = **80 jobs/hour theoretical**
- Realistic: **5-10 jobs/hour** (most videos are larger)

### Multiple workers (future)

If we add 2-3 concurrent workers:
- Need 2-3x VRAM (12-18 GB) → bigger GPU
- 1x MySQL connection (or pool)
- 2-3 ffmpeg processes (CPU)
- **Throughput: 15-30 jobs/hour** with 3 workers

### Network throughput

- 1 Gbps = 125 MB/s
- For 50 MB uploads, max 2.5 uploads/second
- Bandwidth NOT a bottleneck

---

## Latency

### API endpoints (p50/p95 in ms)

| Endpoint | p50 | p95 | Notes |
|---|---|---|---|
| GET /healthz | 5 | 20 | No DB |
| POST /api/auth/login | 50 | 200 | bcrypt is slow |
| GET /api/auth/me | 10 | 50 | Single DB query |
| GET /api/jobs (list) | 30 | 100 | 50 rows, indexed |
| GET /api/jobs/{id} | 20 | 80 | Single row |
| POST /api/jobs | 50 | 200 | DB insert + 401 check |
| GET /api/jobs/{id}/events | 20 | 100 | Indexed query |
| POST /api/preflight | 80 | 250 | nvidia-smi + du + DB |
| GET /api/autosu/runtime | 30 | 150 | DB + nvidia-smi |
| GET /api/dashboard/stats | 100 | 300 | Multiple aggregations |

### WebSocket latency

- Connection upgrade: < 50ms
- Frame publish: < 5ms (in-process)
- Frame receive (browser): < 20ms

### Page load

- TTFB: ~80ms (nginx → FastAPI)
- HTML size: ~50 KB
- JS bundle: ~150 KB (3 files: app.js, i18n.js, deps)
- Total page load: < 500ms on 4G

---

## Scaling Formulas

### When to scale up

**Scale VRAM** (bigger GPU) when:
- Peak VRAM > 90% of available
- `nvidia-smi` shows OOM errors
- Pathumma jobs fail intermittently

**Scale workers** (concurrency) when:
- Queue length > 10 (DB query: `SELECT COUNT(*) WHERE status='pending'`)
- Average wait time > 5 min

**Scale disk** when:
- `/opt` > 90% full
- `df -h` shows high usage
- Old uploads/outputs not being cleaned

**Scale MySQL** when:
- Slow query log > 1 sec queries
- Connections exhausted
- Replication lag (if replicated)

### Capacity math

```
VRAM per concurrent job:  5.5 GB (Pathumma peak)
CPU per concurrent job:   2-4 cores (ffmpeg)
Disk per 1000 jobs:       ~50 GB (inputs + outputs)
Network per 1000 jobs:    ~50 GB (upload + download)
DB rows per 1000 jobs:    ~10,000 (jobs + events)

1000 jobs/month requires:
- VRAM:    5.5 GB (single job)
- CPU:     4 cores steady
- Disk:    50 GB + 50 GB buffer
- Network: 50 GB total
- DB:      < 1 GB
```

### Cost per job

- VPS: $50/month
- ~1000 jobs/month = $0.05/job
- Plus M3 API: $0.001/job (24 cues, 1 batch)
- Plus MySQL: shared (negligible per job)

---

## Optimization Tips

### Reduce VRAM

1. **Use Pathumma medium instead of large** — saves 1.4 GB peak
2. **Unload models after use** — `APP_WHISPER_UNLOAD_AFTER_RUN=1`
3. **Limit cache** — `APP_WHISPER_CACHE_MAX_MODELS=2`
4. **Quantize** — convert to INT8 (saves 50% VRAM, slight accuracy loss)

### Reduce burn time

1. **Use h264_nvenc** — 5-10x faster, slight quality loss
2. **Lower CRF** — 23 (default) → 28 (faster, larger file)
3. **Reduce resolution** — 1080p → 720p (4x faster)
4. **Limit threads** — `-threads 2` if CPU constrained

### Reduce ASR time

1. **Use smaller model** — small instead of large (2x faster)
2. **Reduce audio to 16kHz mono** — Whisper's native format
3. **Skip silence** — VAD to skip silent parts (10-20% speedup)

### Reduce upload time

1. **Use chunked upload** — already default, 5 MB chunks
2. **Compress on client** — webm > mp4 for small files
3. **CDN** — Cloudflare cache for static, direct for uploads

### Reduce DB load

1. **Connection pooling** — currently no pool (TODO)
2. **Indexes** — add `idx_jobs_user_created`, `idx_jobs_status_created`
3. **Vacuum** (SQLite) — weekly

---

## Hardware Sizing

### Current: RTX 3050 6GB (157.85.107.40)

| Use case | Fits? |
|---|---|
| 1 Pathumma job at a time | ✅ (tight) |
| 1 Whisper medium job | ✅ (tight) |
| 2 concurrent jobs | ❌ (need 11 GB peak) |
| 1 job + dubbing (1.9 GB) | ✅ (with smaller model) |

### Recommended upgrades

| Scenario | Hardware | Cost (monthly) |
|---|---|---|
| **Current (single job)** | RTX 3050 6GB | $50 |
| **2 concurrent jobs** | RTX 4060 Ti 16GB | $80 |
| **3-4 concurrent jobs** | RTX A4000 16GB | $150 |
| **Production (5+ concurrent)** | A100 40GB or 2x A4000 | $500+ |

### When to upgrade

- **RTX 3050 → RTX 4060 Ti** when: queue > 5 jobs in 1 hour
- **RTX 4060 Ti → A4000** when: queue > 20 jobs in 1 hour
- **A4000 → A100** when: 100+ concurrent users

---

## Profiling

### Profile a single job

```python
# scripts/profile_job.py
import cProfile
import pstats

def run_job_sync(job_id):
    """Run a job and profile it."""
    profiler = cProfile.Profile()
    profiler.enable()
    
    # Run the job
    job_worker.run_job(job_id)
    
    profiler.disable()
    
    # Print top 20 by cumulative time
    stats = pstats.Stats(profiler).sort_stats('cumulative')
    stats.print_stats(20)

run_job_sync('your-job-id')
```

Output:

```
   ncalls  tottime  percall  cumtime  percall  filename:lineno(function)
        1    0.000    0.000   45.234   45.234  job_worker.py:120(run_job)
        1    0.500    0.500   25.123   25.123  autosu_engine.py:850(_run_ffmpeg_burn)
        1    0.300    0.300    8.456    8.456  autosu_engine.py:300(_extract_cues_pathumma)
        1    2.500    2.500    2.500    2.500  transformers/models/auto/modeling_auto.py:1500(from_pretrained)
        ...
```

### Profile memory

```python
# scripts/memory_profile.py
from memory_profiler import profile

@profile
def run_job_memory(job_id):
    job_worker.run_job(job_id)

run_job_memory('your-job-id')
# Output: line-by-line memory usage
```

### Profile VRAM

```bash
# During a job, run in another terminal:
nvidia-smi pmon -c 60 -s u

# Output: per-process GPU usage every second
```

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Query performance
- **TROUBLESHOOTING.md** — Performance issues
- **RUNBOOK.md** — VRAM management
- **docs/INCIDENTS.md** — VRAM contention incident
- **CHANGELOG.md** — Performance improvements per version
