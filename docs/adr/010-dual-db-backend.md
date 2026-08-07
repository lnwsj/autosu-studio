# ADR-010: Dual DB Backend (SQLite + MySQL) via Adapter

## Status
Accepted

## Date
2026-08-04

## Context
Need to support both dev (local, no setup) and prod (MySQL on remote host) without code changes.

**Options:**
1. SQLite only (simpler, but no concurrent writes for prod)
2. MySQL only (need MySQL on dev machine)
3. Dual backend via adapter

## Decision
**Dual backend** — adapter in `app/db.py` auto-translates placeholders, abstracts connection.

```python
DB_BACKEND=sqlite  # default, file at data/autosu.db
DB_BACKEND=mysql   # prod, <mysql-host>:3306
```

Adapter features:
- Auto-translate `?` → `%s` for MySQL
- Single `transaction()` context manager
- Single `query_one()` / `query_all()` API
- `row_to_dict()` for both backends

## Consequences
### Positive
- **Zero setup for dev** — `python main.py` just works
- **Same code in prod** — no env-specific branches
- **Easy to test** — use SQLite for tests
- **Easy to switch** — change 1 env var
- **No vendor lock-in** — could add Postgres later

### Negative
- **Lowest common denominator** — can't use MySQL-specific features (JSON, etc.)
- **2 schemas to maintain** — `SCHEMA_SQL_SQLITE` and `SCHEMA_SQL_MYSQL`
- **No connection pooling** — new connection per call (acceptable for low traffic)
- **No migrations** — `init_schema()` only does CREATE IF NOT EXISTS

### Neutral
- All queries use `?` placeholders (SQLite syntax)
- Auto-increment IDs (work in both)
- TEXT vs VARCHAR — adapter handles type diffs

## Alternatives Considered
### SQLite only
- Pro: simplest
- Con: no concurrent writes, can't scale
- Why rejected: not viable for prod

### MySQL only
- Pro: production-grade
- Con: every dev needs MySQL setup
- Why rejected: too much friction

### SQLAlchemy
- Pro: ORM, abstracts DB, migrations
- Con: heavy, complex, opinionated
- Why rejected: overkill for 5 tables, learning curve

## Notes
- See [DATABASE.md](../../DATABASE.md) for full schema and queries
- Adapter in `app/db.py` (~540 lines)
- 5 tables: users, refresh_tokens, jobs, job_events, api_tokens
- Migrations: not yet (TODO Sprint 5 — see CHANGELOG.md)
