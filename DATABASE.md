# 🗄️ AutoSu Studio — Database Reference

> **Audience:** Developers working with the data layer, DBAs, anyone running queries.
> **Last updated:** 2026-08-05
>
> ⚠️ **LEGACY DOC — describes v1.x `freesub.cutdee.com` MySQL deployment.**
> For the current v2.0.0 `aisub.cutdee.com` deployment, the production
> backend is **SQLite WAL** at `/var/lib/aisub-studio/autosu.db`, not
> MySQL. See [`docs/PRODUCTION_ACCEPTANCE_20260806.md`](docs/PRODUCTION_ACCEPTANCE_20260806.md)
> and [`RUNBOOK.md`](RUNBOOK.md) for the authoritative current state.
> The dual-backend adapter (`app/db.py`) is still maintained for tests
> and dev — but production is single-instance SQLite.
> New contributors should start with [`docs/Readme.md`](docs/Readme.md)
> (canonical Thai index) and [`docs/PROGRAM_STUDY.md`](docs/PROGRAM_STUDY.md)
> (the v2.0.0 audit).

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Schema Diagram](#schema-diagram)
3. [Tables in Detail](#tables-in-detail)
4. [Indexes](#indexes)
5. [Adapter Layer](#adapter-layer)
6. [Common Queries](#common-queries)
7. [Migrations](#migrations)
8. [Backup & Restore](#backup--restore)
9. [Performance Tuning](#performance-tuning)
10. [Troubleshooting DB Issues](#troubleshooting-db-issues)

---

## Overview

AutoSu Studio supports **two database backends** via a unified adapter:

| Backend | Use case | Driver | Pros | Cons |
|---|---|---|---|---|
| **SQLite** | Local dev, single-user | Built-in (sqlite3) | Zero setup, file-based | No concurrent writes |
| **MySQL 8** | Production | PyMySQL | Concurrent writes, replication | Requires server |

The application uses **`DB_BACKEND` env var** to switch:
- `DB_BACKEND=sqlite` (default in dev) → `data/autosu.db`
- `DB_BACKEND=mysql` (production) → `62.84.178.0:3306/autosu`

### Schema initialization

On every startup, the app calls `init_schema()` (in `app/db.py`) which runs:
```sql
CREATE TABLE IF NOT EXISTS ...
CREATE INDEX IF NOT EXISTS ...
```

This is **idempotent** — safe to run on every boot.

---

## Schema Diagram

```
┌─────────────────────────────────────┐
│            users                    │
├─────────────────────────────────────┤
│ PK  id                              │
│     email           UNIQUE          │
│     password_hash                   │
│     display_name                    │
│     role            default 'user'  │
│     plan            default 'free'  │
│     status          default 'active'│
│     created_at                      │
│     updated_at                      │
└──────┬──────────────────┬──────────┘
       │                  │
       │ 1:N              │ 1:N
       │                  │
       ▼                  ▼
┌──────────────────┐  ┌──────────────────┐
│  refresh_tokens  │  │    api_tokens    │
├──────────────────┤  ├──────────────────┤
│ PK id            │  │ PK id            │
│ FK user_id       │  │ FK user_id       │
│    token_hash UN │  │    name          │
│    expires_at    │  │    token_hash UN │
│    created_at    │  │    token_prefix  │
│    last_used_at  │  │    created_at    │
└──────────────────┘  │    last_used_at  │
                      └──────────────────┘
                              ▲
                              │ (no FK on user)
                              │
┌──────────────────┐  ┌──────┴───────────┐
│      jobs        │  │                  │
├──────────────────┤  │  user creates    │
│ PK id (UUID)     │  │  tokens for      │
│ FK user_id  ────────┘  their account   │
│    mode          │
│    status        │
│    input_path    │
│    input_filename│
│    input_size    │
│    settings_json │
│    progress_pct  │
│    progress_msg  │
│    error         │
│    output_paths  │
│    total_outputs │
│    total_output_ │
│    bytes         │
│    is_public     │
│    created_at    │
│    started_at    │
│    finished_at   │
└──────┬───────────┘
       │
       │ 1:N
       ▼
┌──────────────────┐
│   job_events     │
├──────────────────┤
│ PK id            │
│ FK job_id        │
│    ts            │
│    level         │
│    message       │
└──────────────────┘
```

---

## Tables in Detail

### `users`

Stores user accounts (registered + guest).

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | INTEGER | PK, AUTO_INCREMENT | Internal user ID |
| `email` | TEXT/VARCHAR(255) | NOT NULL, UNIQUE, COLLATE NOCASE | Email (for registered) or `guest_xxx@anonymous.local` (for guest) |
| `password_hash` | TEXT | NOT NULL | bcrypt hash (60 chars); for guest, random hash (no login) |
| `display_name` | TEXT/VARCHAR(255) | NOT NULL, DEFAULT '' | User-chosen name |
| `role` | TEXT/VARCHAR(32) | NOT NULL, DEFAULT 'user' | `user`, `admin`, `guest` |
| `plan` | TEXT/VARCHAR(32) | NOT NULL, DEFAULT 'free' | `free`, `pro` (future) |
| `status` | TEXT/VARCHAR(32) | NOT NULL, DEFAULT 'active' | `active`, `suspended`, `deleted` |
| `created_at` | TEXT | NOT NULL | ISO 8601 datetime |
| `updated_at` | TEXT | NOT NULL, DEFAULT '' | ISO 8601 datetime |

**Indexes:** `idx_users_email` (UNIQUE on email)

**Sample data:**
```sql
SELECT id, email, display_name, role, plan, status FROM users LIMIT 5;
-- 1 | admin@sj88.online | Admin | user  | free  | active
-- 2 | john@example.com  | John | user  | free  | active
-- 3 | guest_a1b2c3@...  | Guest A1B2 | guest | free | active
```

**Notes:**
- Guest users get `role='guest'`, `plan='free'`, password_hash = random
- Email is case-insensitive (COLLATE NOCASE)
- No soft-delete yet (only `status` field)

---

### `refresh_tokens`

Stores JWT refresh tokens (rotation tracking).

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | INTEGER | PK, AUTO_INCREMENT | Internal ID |
| `user_id` | INTEGER | NOT NULL, FK → users(id) ON DELETE CASCADE | Owner |
| `token_hash` | TEXT | NOT NULL, UNIQUE | SHA-256 hash of refresh token (raw token never stored) |
| `expires_at` | TEXT | NOT NULL | ISO 8601 datetime |
| `created_at` | TEXT | NOT NULL | ISO 8601 datetime |
| `last_used_at` | TEXT | NOT NULL, DEFAULT '' | ISO 8601 datetime of last refresh |

**Indexes:** UNIQUE on `token_hash`

**Sample data:**
```sql
SELECT id, user_id, expires_at, last_used_at FROM refresh_tokens LIMIT 5;
-- 1 | 2 | 2026-08-12T10:00:00 | 2026-08-05T10:30:00
```

**Notes:**
- Refresh tokens last 30 days (configurable via `APP_AUTH_REFRESH_TTL_SEC`)
- When user logs out, token row is deleted (revoke)
- `last_used_at` updated on each refresh

---

### `api_tokens`

Personal Access Tokens (PAT) for CLI/script access.

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | INTEGER | PK, AUTO_INCREMENT | Internal ID |
| `user_id` | INTEGER | NOT NULL, FK → users(id) ON DELETE CASCADE | Owner |
| `name` | TEXT | NOT NULL | User-chosen label (e.g., "my-script") |
| `token_hash` | TEXT | NOT NULL, UNIQUE | SHA-256 hash of full token |
| `token_prefix` | TEXT | NOT NULL | First 12 chars (e.g., "pat_abc12345") for UI display |
| `created_at` | TEXT | NOT NULL | ISO 8601 datetime |
| `last_used_at` | TEXT | NOT NULL, DEFAULT '' | ISO 8601 datetime of last use |

**Indexes:** `idx_api_tokens_user` on `user_id`, UNIQUE on `token_hash`

**Sample data:**
```sql
SELECT id, user_id, name, token_prefix, last_used_at FROM api_tokens;
-- 1 | 2 | my-cli | pat_a1b2c3d4 | 2026-08-05T10:00:00
```

**Notes:**
- Format: `pat_<32-char-random>` (e.g., `pat_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6`)
- Never expire (revoked manually)
- `token_prefix` shown in UI, full token shown only at creation

---

### `jobs`

The main table — stores every job (upload → transcribe → burn).

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | TEXT/VARCHAR(64) | PK | UUID (e.g., `abc-123-def-456`) |
| `user_id` | INTEGER/INT | NOT NULL, FK → users(id) | Owner |
| `mode` | TEXT/VARCHAR(64) | NOT NULL, DEFAULT 'autosu_only' | Job type (only `autosu_only` for now) |
| `status` | TEXT/VARCHAR(32) | NOT NULL, DEFAULT 'pending' | `pending`, `running`, `done`, `error`, `cancelled` |
| `input_path` | TEXT | NOT NULL, DEFAULT '' | Absolute path to uploaded file |
| `input_filename` | TEXT | NOT NULL, DEFAULT '' | Original filename |
| `input_size` | INTEGER | NOT NULL, DEFAULT 0 | File size in bytes |
| `settings_json` | TEXT | NOT NULL, DEFAULT '{}' | Serialized JSON: model_name, template_id, etc. |
| `progress_pct` | INTEGER | NOT NULL, DEFAULT 0 | 0-100 |
| `progress_msg` | TEXT | NOT NULL, DEFAULT '' | Latest progress message |
| `error` | TEXT | NOT NULL, DEFAULT '' | Error message if status=error |
| `output_paths` | TEXT | NOT NULL, DEFAULT '[]' | JSON array of output file paths |
| `total_outputs` | INTEGER | NOT NULL, DEFAULT 0 | Count of output files |
| `total_output_bytes` | INTEGER | NOT NULL, DEFAULT 0 | Sum of output file sizes |
| `is_public` | INTEGER/BOOLEAN | NOT NULL, DEFAULT 0 | 1 = visible in public Gallery |
| `created_at` | TEXT | NOT NULL | ISO 8601 datetime |
| `started_at` | TEXT | NOT NULL, DEFAULT '' | When worker claimed it |
| `finished_at` | TEXT | NOT NULL, DEFAULT '' | When completed (done/error) |

**Indexes:** (see below)

**Sample data:**
```sql
SELECT id, user_id, status, progress_pct, input_filename, is_public
FROM jobs ORDER BY created_at DESC LIMIT 5;
-- 350e34ba-... | 158 | done    | 100 | test_pw4.mp4   | 0
-- eddc07b0-... | 158 | error   | 99  | test_pathumma.mp4 | 0
```

**State machine:**
```
pending → running → done
                  → error
       (cancelled from pending or running)
```

**Settings JSON example:**
```json
{
  "model_name": "pathumma",
  "language": "th",
  "subtitle_template_id": "yellow_pop",
  "max_words_per_line": 4,
  "max_syllables_per_line": 1,
  "ai_spellfix_before_burn": true,
  "speech_check_before_burn": true,
  "font_path": "/usr/share/fonts/.../NotoSansThai-Regular.ttf",
  "position_percent": 88,
  "font_size": 42,
  "font_color": "#FFFFFF",
  "border_color": "#000000",
  "background_color": "#000000",
  "background_opacity": 20
}
```

---

### `job_events`

Append-only log of all events for all jobs (debugging + monitoring).

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | INTEGER | PK, AUTO_INCREMENT | Monotonic ID |
| `job_id` | TEXT | NOT NULL, FK → jobs(id) ON DELETE CASCADE | Job |
| `ts` | TEXT | NOT NULL | ISO 8601 datetime |
| `level` | TEXT | NOT NULL, DEFAULT 'info' | `info`, `progress`, `warn`, `error` |
| `message` | TEXT | NOT NULL | Event message |

**Indexes:** `idx_events_job` on `(job_id, id)` — efficient fetch all events for a job in order.

**Sample data:**
```sql
SELECT id, ts, level, message FROM job_events
WHERE job_id = '350e34ba-...'
ORDER BY id DESC LIMIT 10;
-- 1107 | 2026-08-05T12:35:23 | info    | [mem] post-job cleanup...
-- 1106 | 2026-08-05T12:35:20 | error   | Job failed: ...
-- 1105 | 2026-08-05T12:35:20 | warn    | using last-resort char fallback...
-- 1104 | 2026-08-05T12:35:13 | info    | [AutoSu] pathumma: 24 cues produced
```

**Notes:**
- Cascade delete: deleting a job removes all its events
- `level='error'` is used to mark failure
- WebSocket subscribers get events in real-time

---

## Indexes

| Index | Table | Columns | Type | Purpose |
|---|---|---|---|---|
| `idx_users_email` | users | email | UNIQUE | Email lookup, registration check |
| `idx_api_tokens_user` | api_tokens | user_id | btree | List tokens per user |
| (implicit UNIQUE) | api_tokens | token_hash | UNIQUE | Token verification |
| (implicit UNIQUE) | refresh_tokens | token_hash | UNIQUE | Token verification |
| `idx_events_job` | job_events | (job_id, id) | btree | Events for job in order |
| (recommended) | jobs | (user_id, status) | btree | List user's running jobs |
| (recommended) | jobs | (status, created_at) | btree | Worker poll: oldest pending first |
| (recommended) | jobs | is_public | btree | Gallery query |

> **Note:** Some indexes are declared in `app/db.py` `init_schema()`, but not all are explicitly created. If you see slow queries, add them via migration.

---

## Adapter Layer

`app/db.py` (537 lines) provides a unified API over both backends.

### Placeholder translation

SQLite uses `?`, MySQL uses `%s`. The adapter auto-translates:

```python
def _adapt_sql(query: str) -> str:
    if _backend() == "mysql":
        return query.replace("?", "%s")
    return query
```

So you write `WHERE id = ?` and it works on both.

### Connection management

```python
# app/db.py
def get_connection():
    if _backend() == "mysql":
        return pymysql.connect(...)  # new connection per call
    else:
        return sqlite3.connect("data/autosu.db")
```

- SQLite: file-based, no pool needed
- MySQL: **new connection per call** (not pooled) — adequate for low traffic, can be improved

### Context manager

```python
@contextmanager
def transaction():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

Use for any multi-step operation:

```python
with transaction() as conn:
    conn.execute("INSERT INTO jobs ...", (...))
    conn.execute("INSERT INTO job_events ...", (...))
    # auto-commit on exit
```

### Row adapter

```python
def row_to_dict(row, cursor) -> dict:
    """Convert DB row to dict (works for both sqlite3.Row and pymysql cursor)."""
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}
```

---

## Common Queries

### List user's jobs (with filter)

```sql
SELECT id, status, input_filename, progress_pct, created_at
FROM jobs
WHERE user_id = ?
  AND status IN ('done', 'error')  -- optional filter
  AND input_filename LIKE '%search%'  -- optional search
ORDER BY created_at DESC
LIMIT 50;
```

### Worker claim (atomic)

```sql
UPDATE jobs
SET status = 'running', started_at = ?
WHERE id = (
  SELECT id FROM jobs
  WHERE status = 'pending'
  ORDER BY created_at ASC
  LIMIT 1
)
AND status = 'pending';

-- If affected rows = 1, claimed successfully
```

### Job with events (for detail page)

```sql
-- Job
SELECT * FROM jobs WHERE id = ?;

-- Events
SELECT id, ts, level, message
FROM job_events
WHERE job_id = ?
ORDER BY id ASC;
```

### Dashboard stats

```sql
-- Per user
SELECT
  COUNT(*) AS total_jobs,
  SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS total_done,
  SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS total_error,
  SUM(total_output_bytes) AS total_output_bytes
FROM jobs WHERE user_id = ?;

-- Time-based
SELECT COUNT(*) AS today_jobs FROM jobs
WHERE user_id = ? AND created_at >= date('now');
```

### Public gallery

```sql
SELECT id, input_filename, output_paths, created_at
FROM jobs
WHERE is_public = 1 AND status = 'done'
ORDER BY created_at DESC
LIMIT 50;
```

### Recover stale jobs (startup)

```sql
-- Jobs stuck in 'running' for > 30 min (crashed worker)
UPDATE jobs
SET status = 'error',
    error = 'worker crashed, recovered at startup',
    finished_at = ?
WHERE status = 'running'
  AND started_at < ?;  -- 30 min ago
```

### Cleanup old uploads (cron)

```sql
-- Delete jobs older than 30 days, plus their files
DELETE FROM jobs WHERE created_at < ?;
-- Cascade deletes job_events
-- Manually delete files from /opt/autosu-studio/data/uploads/, outputs/
```

### Token verification (per API call)

```sql
-- Personal access token
SELECT u.id, u.email, u.role, u.plan, u.status
FROM api_tokens t
JOIN users u ON t.user_id = u.id
WHERE t.token_hash = ? AND u.status = 'active';

-- Update last_used_at
UPDATE api_tokens SET last_used_at = ? WHERE token_hash = ?;
```

---

## Migrations

### SQLite → MySQL

If you start with SQLite and need to move to MySQL (e.g., for production):

```bash
# 1. Dump SQLite
python3 -c "
import sqlite3
conn = sqlite3.connect('data/autosu.db')
for table in ['users', 'refresh_tokens', 'jobs', 'job_events', 'api_tokens']:
    for row in conn.execute(f'SELECT * FROM {table}'):
        print(row)
" > /tmp/dump.txt

# 2. Transform + load to MySQL
python3 scripts/migrate_sqlite_to_mysql.py

# 3. Update .env
echo "DB_BACKEND=mysql" >> .env
sudo systemctl restart autosu-studio.service

# 4. Verify
curl http://localhost:55501/api/auth/me -H "Authorization: Bearer <pat>"
```

### MySQL → MySQL (zero-downtime)

For moving to a new MySQL host:

```bash
# 1. Dump
mysqldump -h old-host -u autosu -p autosu > autosu-$(date +%Y%m%d).sql

# 2. Load
mysql -h new-host -u autosu -p autosu < autosu-20260805.sql

# 3. Update .env
sed -i 's/DB_HOST=old-host/DB_HOST=new-host/' .env

# 4. Restart
sudo systemctl restart autosu-studio.service
```

### Adding a new column

Example: add `output_format` to jobs table

```python
# In app/db.py, update SCHEMA_SQL_SQLITE and SCHEMA_SQL_MYSQL:
# ALTER TABLE jobs ADD COLUMN output_format TEXT NOT NULL DEFAULT 'mp4'

# But init_schema() only does CREATE TABLE IF NOT EXISTS.
# For real migrations, use a migration tool like Alembic.
```

> **TODO (Sprint 5):** Integrate Alembic for proper migrations.

---

## Backup & Restore

### SQLite backup

```bash
# Hot backup (safe — SQLite uses WAL)
sqlite3 data/autosu.db ".backup '/backups/autosu-$(date +%Y%m%d).db'"

# Or just copy (safe when not writing):
cp data/autosu.db /backups/autosu-$(date +%Y%m%d).db
```

### MySQL backup

```bash
# Full dump
mysqldump -h 62.84.178.0 -u autosu -p autosu > /backups/autosu-$(date +%Y%m%d).sql

# Compressed
mysqldump -h 62.84.178.0 -u autosu -p autosu | gzip > /backups/autosu-$(date +%Y%m%d).sql.gz

# Restore
mysql -h 62.84.178.0 -u autosu -p autosu < /backups/autosu-20260805.sql
```

### Automated (cron)

Add to `/etc/cron.d/autosu-backup`:

```cron
# Daily backup at 3 AM
0 3 * * * sj88 /opt/autosu-studio/scripts/backup.sh
```

(See `docs/RECIPES/automated-backup.md` for full script)

---

## Performance Tuning

### Indexes to add (if slow)

```sql
-- If "list user jobs" is slow:
CREATE INDEX idx_jobs_user_created ON jobs(user_id, created_at DESC);

-- If worker claim is slow:
CREATE INDEX idx_jobs_status_created ON jobs(status, created_at);

-- If gallery is slow:
CREATE INDEX idx_jobs_public_created ON jobs(is_public, created_at DESC);
```

### MySQL connection pooling

Currently: new connection per query. For higher traffic, add pool:

```python
# Future improvement (app/db.py)
from dbutils.pooled_db import PooledDB

_pool = PooledDB(
    creator=pymysql,
    maxconnections=10,
    mincached=2,
    **mysql_config
)

def get_connection():
    if _backend() == "mysql":
        return _pool.connection()
    return sqlite3.connect("data/autosu.db")
```

### Query optimization

```sql
-- Bad: full table scan
SELECT * FROM jobs WHERE json_extract(settings_json, '$.model_name') = 'pathumma';

-- Good: add index on extracted value (MySQL 8+) or use computed column
ALTER TABLE jobs ADD COLUMN model_name VARCHAR(32) GENERATED ALWAYS AS (json_extract(settings_json, '$.model_name')) STORED;
CREATE INDEX idx_jobs_model ON jobs(model_name);
```

### Cleanup

```sql
-- Delete events older than 90 days (keep job summary, drop events)
DELETE FROM job_events WHERE ts < datetime('now', '-90 days');

-- Vacuum SQLite to reclaim space
VACUUM;
```

---

## Troubleshooting DB Issues

### "database or disk is full"

```bash
# Check disk
df -h /var/lib/mysql /opt  # MySQL host
df -h /opt                  # app host

# If full, clean up:
mysql -e "DELETE FROM job_events WHERE ts < NOW() - INTERVAL 30 DAY;"
mysql -e "DELETE FROM jobs WHERE created_at < NOW() - INTERVAL 30 DAY AND status IN ('done', 'error');"
```

### "OperationalError: unable to open database file" (SQLite)

```bash
# Check permissions
ls -la /opt/autosu-studio/data/
# Should be: -rw-r--r-- 1 sj88 sj88 autosu.db
# If not:
sudo chown sj88:sj88 /opt/autosu-studio/data/autosu.db
sudo chmod 644 /opt/autosu-studio/data/autosu.db
```

### "OperationalError: (2002, \"Can't connect to MySQL server\")"

```bash
# Test from app host
mysql -h 62.84.178.0 -u autosu -p -e "SELECT 1"

# If timeout, check firewall
sudo ufw status  # on MySQL host

# If "Access denied", check user
mysql -h 62.84.178.0 -u root -p -e "SHOW GRANTS FOR 'autosu'@'%'"
```

### "Lock wait timeout exceeded" (MySQL)

```sql
-- Find blocking queries
SELECT * FROM information_schema.innodb_lock_waits;

-- Kill blocker
KILL <thread_id>;
```

### "UNIQUE constraint failed: users.email" (guest user)

Normal — guest users have random emails like `guest_a1b2c3@anonymous.local`. If you see this, the random generator had a collision (rare). Just retry the request.

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **RUNBOOK.md** — Day-to-day DB operations
- **TROUBLESHOOTING.md** — Common issues
- **app/db.py** — Source code (537 lines)
