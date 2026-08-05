# ADR-007: In-Process Pub-Sub for WebSocket (Not Redis)

## Status
Accepted

## Date
2026-08-04

## Context
Need real-time progress from worker to browser via WebSocket. Options:
- **Redis pub-sub** — separate service, cross-process
- **In-process pub-sub** — Python dict + asyncio.Queue
- **Database polling** — JS polls every 1s

**Constraints:**
- Single process (per ADR-006)
- Low subscriber count (~1-10 concurrent WebSockets)
- No need for cross-process communication

## Decision
**Use in-process pub-sub** — Python dict mapping `job_id → list[asyncio.Queue]`, worker calls `publish_threadsafe()`.

## Consequences
### Positive
- **No Redis** — saves a service to operate
- **Low latency** — no network hop, in-memory
- **Simple** — 50 lines in `app/realtime.py`
- **Auto-cleanup** — Queue removed on disconnect
- **Thread-safe** — `loop.call_soon_threadsafe()` for cross-thread

### Negative
- **Single process only** — can't scale WebSocket across machines
- **Memory** — each subscriber holds a Queue (small, but not zero)
- **No replay** — messages lost if no subscriber

### Neutral
- Subscribers register on `WS /ws/jobs/{id}` connect
- Unregister on disconnect (finally block)
- Worker publishes via `asyncio.run_coroutine_threadsafe(queue.put(msg), loop)`

## Alternatives Considered
### Redis pub-sub
- Pro: cross-process, persistent (with config), scalable
- Con: another service to operate, latency overhead
- Why rejected: not needed for single-process

### DB polling
- Pro: dead simple, no extra code
- Con: 1s lag, DB load (60 queries/min per job)
- Why rejected: not real-time enough, DB load

### Server-Sent Events (SSE)
- Pro: simpler than WS, one-way
- Con: limited to one direction (we need progress: server → client)
- Why rejected: we don't need client → server messages

## Notes
- See `app/realtime.py` for implementation
- WebSocket endpoint: `/ws/jobs/{id}`
- See [ARCHITECTURE.md](../../ARCHITECTURE.md#data-flow-diagrams) for sequence diagram
- See [TROUBLESHOOTING.md](../../TROUBLESHOOTING.md#websocket-disconnects) for nginx upgrade issues
