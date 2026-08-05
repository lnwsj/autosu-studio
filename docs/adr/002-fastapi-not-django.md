# ADR-002: Use FastAPI (Not Django or Flask)

## Status
Accepted

## Date
2026-08-04

## Context
Need a Python web framework for the rebuild. Requirements:
- Async support (WebSocket, multiple concurrent uploads)
- Auto-generated OpenAPI docs (developer experience)
- Type-driven (Pydantic for request/response validation)
- Easy to learn (single developer)
- Active community + good performance

**Options considered:**
1. Django + DRF (heavy, sync, batteries-included)
2. Flask + Flask-RESTful (light, sync, mature)
3. FastAPI (modern, async, type-driven)
4. aiohttp (low-level, async)

## Decision
**Use FastAPI** with uvicorn ASGI server.

## Consequences
### Positive
- **Async by default** — handles WebSocket + uploads naturally
- **Pydantic** — type-driven validation, auto OpenAPI
- **Auto docs** — `/docs` and `/redoc` from FastAPI
- **Performance** — among the fastest Python frameworks
- **Modern Python** — type hints, async/await, 3.12+
- **WebSocket support** — first-class, no extensions needed
- **Dependency injection** — `Depends()` for auth, DB, etc.

### Negative
- **Newer framework** — smaller ecosystem than Django/Flask
- **No admin panel** — Django's admin is hard to beat
- **No ORM** — have to use SQLAlchemy/Tortoise/raw (chose raw for simplicity)

### Neutral
- 5 routers, 45 endpoints — not massive
- Auth/permissions implemented by hand (not Django middleware)

## Alternatives Considered
### Django + DRF
- Pro: batteries-included, admin, ORM, auth
- Con: 8 MB install, sync (bad for WebSocket), heavy for our needs
- Why rejected: too heavy, no async, slow for our use case

### Flask + Flask-RESTful
- Pro: lightweight, mature, lots of extensions
- Con: sync, no built-in async, manual OpenAPI
- Why rejected: sync is a problem for WebSocket, manual OpenAPI is pain

### aiohttp
- Pro: low-level, fast
- Con: low-level (have to write router, validation, etc.)
- Why rejected: too low-level for our team

## Notes
- Auto-generated OpenAPI at `/openapi.json` (for client SDK generation)
- Swagger UI at `/docs`, ReDoc at `/redoc`
- Single uvicorn process handles HTTP + WebSocket
