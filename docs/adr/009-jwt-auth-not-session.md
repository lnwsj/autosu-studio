# ADR-009: JWT Auth with Refresh Tokens (Not Server Sessions)

## Status
Accepted

## Date
2026-08-04

## Context
Need to pick an auth strategy. Options:
- **Server-side sessions** — store session in DB/Redis, cookie with session ID
- **JWT (stateless)** — token contains user info, signed
- **JWT + refresh tokens** — short-lived access, long-lived refresh

**Requirements:**
- Web app (browser)
- API access (CLI, future SDK)
- Mobile-friendly (future)
- Stateless (no Redis)

## Decision
**Use JWT with refresh tokens**:
- Access token: 15 min TTL (`APP_AUTH_ACCESS_TTL_SEC=900`)
- Refresh token: 30 day TTL (`APP_AUTH_REFRESH_TTL_SEC=2592000`)
- Refresh stored in DB (rotation tracking)
- Bearer auth header for API, cookies for web

## Consequences
### Positive
- **Stateless access** — no DB lookup per request (just verify signature)
- **Cross-platform** — works for web, CLI, mobile
- **No Redis** — refresh tokens in MySQL
- **Token rotation** — refresh on each use, security++
- **Revocable** — delete refresh row = instant logout
- **Standard** — JWT well-supported (libs in every language)

### Negative
- **Can't revoke access token** — 15 min window
- **Token in localStorage** — XSS risk (consider HttpOnly cookies)
- **Token size** — 200+ bytes per request (negligible)
- **Refresh complexity** — client must handle 401 → refresh → retry

### Neutral
- `APP_AUTH_SECRET` env var (random 64+ chars)
- bcrypt for passwords (12 rounds)
- PAT for long-lived API access (separate table)

## Alternatives Considered
### Server-side sessions
- Pro: instant revoke, smaller cookies
- Con: DB lookup per request, harder for CLI/mobile
- Why rejected: more complex, worse for API

### JWT only (no refresh)
- Pro: simplest
- Con: long TTL = security risk, short TTL = re-login
- Why rejected: 15 min = terrible UX, 30 days = terrible security

### OAuth2 / OIDC
- Pro: standard, third-party (Google login, etc.)
- Con: more complex, depends on external IdP
- Why rejected: not needed yet, can add later

## Notes
- See [GLOSSARY.md](../../GLOSSARY.md) for JWT/PAT/bcrypt terms
- See [SECURITY.md](../../SECURITY.md) for secret handling
- Access: `Authorization: Bearer <token>` header
- Refresh: stored in `refresh_tokens` table, SHA-256 hashed
- PAT: `pat_<32-char>` format, in `api_tokens` table
