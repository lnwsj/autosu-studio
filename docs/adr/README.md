# 📐 Architecture Decision Records (ADRs)

> **Audience:** Developers, architects, future maintainers who want to understand WHY decisions were made.
> **Format:** [Michael Nygard's ADR template](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)
> **Last updated:** 2026-08-05

---

## What is an ADR?

An **Architecture Decision Record** captures an important architectural decision: the context, the options considered, the decision made, and the consequences (good and bad).

ADRs are **immutable** — once written, they don't change. If a decision is reversed, write a NEW ADR that supersedes the old one (with a link).

---

## Index

| ADR | Title | Status | Date |
|---|---|---|---|
| [ADR-001](001-rebuild-from-scratch.md) | Rebuild from scratch (not trim existing codebase) | Accepted | 2026-08-04 |
| [ADR-002](002-fastapi-not-django.md) | Use FastAPI (not Django or Flask) | Accepted | 2026-08-04 |
| [ADR-003](003-mysql-not-postgres.md) | Use MySQL 8 (not PostgreSQL or MongoDB) | Accepted | 2026-08-04 |
| [ADR-004](004-pathumma-not-whisper-only.md) | Use Pathumma as primary Thai ASR | Accepted | 2026-08-05 |
| [ADR-005](005-vanilla-js-not-react.md) | Vanilla JS frontend (no React/Vue/build step) | Accepted | 2026-08-04 |
| [ADR-006](006-in-process-worker-not-celery.md) | In-process worker thread (not Celery/Redis Queue) | Accepted | 2026-08-04 |
| [ADR-007](007-in-process-pubsub-not-redis.md) | In-process pub-sub for WebSocket (not Redis) | Accepted | 2026-08-04 |
| [ADR-008](008-cut-tts-sso-veo.md) | Cut TTS, Class SSO, and VEO features | Accepted | 2026-08-04 |
| [ADR-009](009-jwt-auth-not-session.md) | JWT auth with refresh tokens (not server sessions) | Accepted | 2026-08-04 |
| [ADR-010](010-dual-db-backend.md) | Dual DB backend (SQLite + MySQL) via adapter | Accepted | 2026-08-04 |
| [ADR-011](011-m3-not-m2.7.md) | Use M3 (Anthropic-compat) for AI features | Accepted | 2026-08-05 |
| [ADR-012](012-vps-not-cloud.md) | Single VPS deploy (not AWS/GCP) | Accepted | 2026-08-04 |

---

## ADR Lifecycle

```
Proposed → Accepted → (Deprecated) → Superseded by ADR-XXX
                ↓
            Rejected (rare)
```

- **Proposed** — under discussion
- **Accepted** — implemented, current
- **Deprecated** — no longer relevant (project ended, etc.)
- **Superseded** — replaced by a new ADR (with link)
- **Rejected** — considered but not adopted

---

## How to write a new ADR

1. Copy `template.md` to `NNN-short-name.md` (next number)
2. Fill in all sections
3. Add to index above (chronological order)
4. Commit: `docs(adr): add ADR-NNN <title>`

### Template

```markdown
# ADR-NNN: <Title>

## Status
Proposed | Accepted | Deprecated | Superseded by ADR-XXX

## Date
YYYY-MM-DD

## Context
What is the issue? What constraints exist?

## Decision
What did we choose to do?

## Consequences
What becomes easier? What becomes harder?

## Alternatives Considered
What other options were evaluated? Why rejected?
```

---

## Why we keep ADRs

- **Onboarding** — new devs read 5-10 ADRs and understand the architecture
- **Avoid re-litigation** — "why don't we use React?" — answer: ADR-005
- **History** — when a decision is reversed, future you can see what was tried
- **Communication** — explicit agreement vs implicit tribal knowledge

---

## When to write an ADR

Write an ADR when:

- ✅ Choosing between 2+ viable technical options
- ✅ Adopting a new library or framework
- ✅ Making a decision that's hard to reverse (DB choice, language choice)
- ✅ Cutting a feature (the "why not" matters)
- ✅ A decision affects the team or community

Don't write an ADR for:

- ❌ Trivial choices (which logging library — just pick one)
- ❌ Reversible decisions (config changes)
- ❌ Implementation details (private function naming)

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **CHANGELOG.md** — Version history
- **CONTRIBUTING.md** — How to contribute
