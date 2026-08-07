# ADR-003: Use MySQL 8 (Not PostgreSQL or MongoDB)

## Status
Accepted

## Date
2026-08-04

## Context
Need a production database. Requirements:
- Concurrent writes (multi-user)
- Familiar to most developers
- Cheap / widely available
- SQL (relational data: users, jobs, events)
- Admin tools (phpMyAdmin, MySQL Workbench, etc.)

**Existing infrastructure:** Already have MySQL 8 on `<mysql-host>:3306` running subcut.

**Options considered:**
1. MySQL 8 (existing on shared host)
2. PostgreSQL 15 (need to install)
3. SQLite (file-based, no concurrency)
4. MongoDB (NoSQL, document-based)

## Decision
**Use MySQL 8** on the existing shared host, with SQLite as fallback for dev (via `DB_BACKEND` env var).

## Consequences
### Positive
- **Reuses existing infrastructure** — no new host needed
- **Free** — already paid for the host
- **Concurrent writes** — production-ready
- **Familiar** — most devs know MySQL
- **PyMySQL** — pure-Python driver, no C deps
- **Auto-translate placeholders** — adapter translates `?` ↔ `%s`

### Negative
- **Less feature-rich than Postgres** — no JSONB, no arrays, no full-text search built-in
- **Shared host** — contention with subcut (acceptable, low traffic)
- **Remote access** — adds latency vs local DB

### Neutral
- Schema: 5 tables, simple relations
- SQL: standard (no vendor-specific features)

## Alternatives Considered
### PostgreSQL
- Pro: more features (JSONB, arrays, full-text), better for analytics
- Con: need new host, more to learn
- Why rejected: overkill for our simple schema, MySQL is free

### SQLite
- Pro: zero-config, file-based, perfect for dev
- Con: no concurrent writes (problem for prod)
- Why rejected: not for production, but kept as dev backend

### MongoDB
- Pro: flexible schema, fast for some queries
- Con: not relational (we have FKs), not SQL (team prefers SQL)
- Why rejected: wrong fit for our data model

## Notes
- See [DATABASE.md](../../DATABASE.md) for full schema
- Dual backend via `DB_BACKEND=sqlite|mysql` env var
- Placeholder auto-translation in `app/db.py`
- Connection: `<mysql-host>:3306` (PyMySQL, no pool yet)
