# ADR-006: In-Process Worker Thread (Not Celery/Redis Queue)

## Status
Accepted

## Date
2026-08-04

## Context
Need a background worker for processing jobs. Options:
- **External queue (Celery, RQ)** — separate process, Redis/RabbitMQ
- **In-process thread** — single Python process, threads
- **In-process async** — same event loop as FastAPI

**Constraints:**
- VRAM budget: 6 GB (RTX 3050), only fits 1 job at a time
- Low traffic: ~1-5 jobs/hour
- No need for distributed processing
- Single VPS deploy

## Decision
**Use in-process worker thread** (`app/workers/job_worker.py`), poll DB every 0.5s, process one job at a time.

## Consequences
### Positive
- **No Redis/RabbitMQ** — saves a service to operate
- **No Celery** — saves a Python dep + complexity
- **Same process** — easier debugging (one process to inspect)
- **Auto-restart** — systemd restarts everything together
- **Simple** — 415 lines, one thread

### Negative
- **Single point of failure** — if process dies, no workers
- **No distributed** — can't scale to multiple machines (yet)
- **Polls DB** — adds DB load (~2 queries/sec)
- **No job priority** — FIFO only

### Neutral
- 1 job at a time (matches VRAM budget)
- DB is source of truth (recoverable from DB)
- Atomic claim via `UPDATE ... WHERE status=pending`

## Alternatives Considered
### Celery + Redis
- Pro: battle-tested, distributed, retries, monitoring
- Con: 3+ services to operate (Celery, Redis, Beat), complex
- Why rejected: overkill for our scale, more to break

### RQ (Redis Queue)
- Pro: simpler than Celery, Pythonic
- Con: still needs Redis
- Why rejected: Redis is a new service to manage

### In-process async (same event loop)
- Pro: no thread, no GIL
- Con: blocks the event loop during heavy work (ASR, ffmpeg)
- Why rejected: would block HTTP responses for 30+ seconds

## Notes
- See [ARCHITECTURE.md](../../ARCHITECTURE.md) for the process model
- See [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md#job-stuck-in-pending) for stuck job recovery
- Worker recovery on startup: marks running > 30 min as error
- Future (Sprint 5+): consider Celery if we need > 1 concurrent job
