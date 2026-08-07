# 🍳 Recipe: Add a New API Router (Endpoint Group)

> **Goal:** Add a new group of related API endpoints (e.g., Webhooks, Notifications, Audit Log).
> **Time:** 1-2 hours
> **Audience:** Backend developers

---

## 📋 Prerequisites

- [ ] Understanding of FastAPI + Pydantic
- [ ] Access to the codebase (`app/routers/`)
- [ ] DB table created (if needed)

---

## 🎯 When to use this recipe

Use this recipe when:
- ✅ Adding a new feature that needs its own endpoints
- ✅ Grouping related endpoints (e.g., all webhook stuff)
- ✅ Splitting an existing router that's getting too big

Don't use this for:
- ❌ Adding a single endpoint to an existing router — just edit that file
- ❌ Adding a utility function — add to `app/services/`
- ❌ Adding a static file — different (nginx config)

---

## 📊 Step 1: Design the API

### Define the endpoints

Before coding, list out:

| Method | Path | Purpose | Auth? | Request | Response |
|---|---|---|---|---|---|
| GET | `/api/<group>` | List all | Yes | — | `List[T]` |
| GET | `/api/<group>/{id}` | Get one | Yes | — | `T` |
| POST | `/api/<group>` | Create | Yes | `CreateT` | `T` |
| PATCH | `/api/<group>/{id}` | Update | Yes | `UpdateT` | `T` |
| DELETE | `/api/<group>/{id}` | Delete | Yes | — | `204` |

### Example: Webhooks

| Method | Path | Purpose | Auth? |
|---|---|---|---|
| GET | `/api/webhooks` | List user's webhooks | Yes |
| POST | `/api/webhooks` | Create webhook | Yes |
| PATCH | `/api/webhooks/{id}` | Update URL or events | Yes |
| DELETE | `/api/webhooks/{id}` | Delete | Yes |
| POST | `/api/webhooks/{id}/test` | Send test event | Yes |

---

## 💻 Step 2: Create the router file

### Choose the file name

```
app/routers/<group>.py
```

For webhooks: `app/routers/webhooks.py`

### Skeleton

```python
# app/routers/webhooks.py
"""Webhooks API — manage user-configured HTTP callbacks for job events."""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, HttpUrl
from typing import Optional, List
import secrets

from app.deps import get_current_user
from app.db import transaction, query_all, query_one
from app.services import webhook_service  # create this too

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


# === Pydantic models ===

class WebhookOut(BaseModel):
    id: int
    url: str
    events: List[str]
    created_at: str
    last_triggered_at: Optional[str] = None
    
    class Config:
        from_attributes = True


class WebhookCreate(BaseModel):
    url: HttpUrl  # validates URL format
    events: List[str] = Field(..., min_items=1)
    # e.g., ["job.done", "job.error"]


class WebhookUpdate(BaseModel):
    url: Optional[HttpUrl] = None
    events: Optional[List[str]] = None


# === Endpoints ===

@router.get("", response_model=List[WebhookOut])
async def list_webhooks(user: dict = Depends(get_current_user)):
    """List all webhooks for the current user."""
    rows = query_all(
        "SELECT id, url, events, created_at, last_triggered_at "
        "FROM webhooks WHERE user_id = ? ORDER BY created_at DESC",
        (int(user["id"]),)
    )
    return rows


@router.post("", response_model=WebhookOut, status_code=status.HTTP_201_CREATED)
async def create_webhook(
    payload: WebhookCreate,
    user: dict = Depends(get_current_user),
):
    """Create a new webhook."""
    # Validate events
    valid_events = {"job.done", "job.error", "job.start"}
    for event in payload.events:
        if event not in valid_events:
            raise HTTPException(400, f"Invalid event: {event}")
    
    # Generate secret for HMAC signing
    secret = secrets.token_hex(32)
    
    # Insert
    with transaction() as conn:
        cursor = conn.execute(
            "INSERT INTO webhooks (user_id, url, events, secret, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (int(user["id"]), str(payload.url), ",".join(payload.events), secret,
             datetime.now().isoformat())
        )
        webhook_id = cursor.lastrowid
    
    # Return
    row = query_one("SELECT * FROM webhooks WHERE id = ?", (webhook_id,))
    return row


@router.patch("/{webhook_id}", response_model=WebhookOut)
async def update_webhook(
    webhook_id: int,
    payload: WebhookUpdate,
    user: dict = Depends(get_current_user),
):
    """Update a webhook (URL or events)."""
    # Verify ownership
    existing = query_one(
        "SELECT * FROM webhooks WHERE id = ? AND user_id = ?",
        (webhook_id, int(user["id"]))
    )
    if not existing:
        raise HTTPException(404, "Webhook not found")
    
    # Build update
    updates = []
    params = []
    if payload.url is not None:
        updates.append("url = ?")
        params.append(str(payload.url))
    if payload.events is not None:
        updates.append("events = ?")
        params.append(",".join(payload.events))
    
    if updates:
        params.append(webhook_id)
        with transaction() as conn:
            conn.execute(
                f"UPDATE webhooks SET {', '.join(updates)} WHERE id = ?",
                params
            )
    
    return query_one("SELECT * FROM webhooks WHERE id = ?", (webhook_id,))


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(
    webhook_id: int,
    user: dict = Depends(get_current_user),
):
    """Delete a webhook."""
    with transaction() as conn:
        cursor = conn.execute(
            "DELETE FROM webhooks WHERE id = ? AND user_id = ?",
            (webhook_id, int(user["id"]))
        )
        if cursor.rowcount == 0:
            raise HTTPException(404, "Webhook not found")
    return None


@router.post("/{webhook_id}/test", status_code=status.HTTP_202_ACCEPTED)
async def test_webhook(
    webhook_id: int,
    user: dict = Depends(get_current_user),
):
    """Send a test event to the webhook."""
    webhook = query_one(
        "SELECT * FROM webhooks WHERE id = ? AND user_id = ?",
        (webhook_id, int(user["id"]))
    )
    if not webhook:
        raise HTTPException(404, "Webhook not found")
    
    # Send test event (async, don't block)
    await webhook_service.send_test_event(webhook)
    
    return {"status": "test queued"}
```

---

## 🗄️ Step 3: Add database table (if needed)

### Add to schema

File: `app/db.py`, find `SCHEMA_SQL_SQLITE` and `SCHEMA_SQL_MYSQL`:

```sql
-- Add to both:
CREATE TABLE IF NOT EXISTS webhooks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    url             TEXT NOT NULL,
    events          TEXT NOT NULL,  -- comma-separated
    secret          TEXT NOT NULL,  -- for HMAC signing
    created_at      TEXT NOT NULL,
    last_triggered_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_webhooks_user ON webhooks(user_id);
```

```sql
-- For MySQL:
CREATE TABLE IF NOT EXISTS webhooks (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    url             TEXT NOT NULL,
    events          TEXT NOT NULL,
    secret          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    last_triggered_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX idx_webhooks_user ON webhooks(user_id);
```

### Migration for existing prod

```bash
# For MySQL prod (run manually on <mysql-host>):
mysql -h <mysql-host> -u autosu -p autosu <<'EOF'
CREATE TABLE IF NOT EXISTS webhooks (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    url             TEXT NOT NULL,
    events          TEXT NOT NULL,
    secret          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    last_triggered_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX idx_webhooks_user ON webhooks(user_id);
EOF
```

---

## 🔌 Step 4: Register the router

### In `app/main.py`

```python
# Find the router imports section (search for "from app.routers")
from app.routers import (
    auth, uploads, jobs, autosu, preflight, normalize,
    preview, dashboard, gallery, api_tokens, health, ws,
    webhooks,  # <-- ADD THIS
)

# Find where routers are mounted (search for "app.include_router")
# Add:
app.include_router(webhooks.router)
```

---

## 🔐 Step 5: Add service layer (recommended)

### Why a service?

- Business logic in service, not router
- Reusable across multiple routers
- Testable in isolation

### Create `app/services/webhook_service.py`

```python
"""Webhook service — send HTTP callbacks for job events."""
import hmac
import hashlib
import httpx
import json
import logging
from datetime import datetime

log = logging.getLogger(__name__)


async def send_test_event(webhook: dict):
    """Send a test event to the webhook URL."""
    payload = {
        "event": "test",
        "timestamp": datetime.now().isoformat(),
        "data": {"message": "This is a test event from AutoSu Studio"},
    }
    await _send_webhook(webhook, payload)


async def send_job_event(webhook: dict, event: str, job: dict):
    """Send a job event to the webhook URL."""
    payload = {
        "event": event,  # "job.done", "job.error", etc.
        "timestamp": datetime.now().isoformat(),
        "data": {
            "job_id": job["id"],
            "status": job["status"],
            "input_filename": job["input_filename"],
        },
    }
    await _send_webhook(webhook, payload)


async def _send_webhook(webhook: dict, payload: dict):
    """Send a webhook with HMAC signature."""
    body = json.dumps(payload)
    signature = hmac.new(
        webhook["secret"].encode(),
        body.encode(),
        hashlib.sha256
    ).hexdigest()
    
    headers = {
        "Content-Type": "application/json",
        "X-AutoSu-Signature": f"sha256={signature}",
        "X-AutoSu-Event": payload["event"],
    }
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(webhook["url"], content=body, headers=headers)
            log.info(f"Webhook {webhook['id']} → {response.status_code}")
            
            # Update last_triggered_at
            from app.db import transaction
            with transaction() as conn:
                conn.execute(
                    "UPDATE webhooks SET last_triggered_at = ? WHERE id = ?",
                    (datetime.now().isoformat(), webhook["id"])
                )
    except Exception as e:
        log.error(f"Webhook {webhook['id']} failed: {e}")
        # Don't raise — webhook failure shouldn't break main flow
```

### Hook into events

In `app/workers/job_worker.py` (or wherever jobs complete):

```python
# After job_service.complete_job()
import asyncio
from app.services import webhook_service

# Send webhooks
def notify_webhooks(job, event):
    webhooks = query_all(
        "SELECT * FROM webhooks WHERE user_id = ? AND events LIKE ?",
        (job["user_id"], f"%{event}%")
    )
    for webhook in webhooks:
        # Fire and forget (don't block worker)
        asyncio.create_task(webhook_service.send_job_event(webhook, event, job))

# Call when job done:
notify_webhooks(job, "job.done")

# Call when job error:
notify_webhooks(job, "job.error")
```

---

## 🧪 Step 6: Test

### Manual test

```bash
# 1. Restart service
sudo systemctl restart autosu-studio.service

# 2. Check endpoint appears
curl -s http://localhost:55501/openapi.json | jq '.paths | keys' | grep webhook

# 3. Test with auth
TOKEN=$(curl -s -X POST http://localhost:55501/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "test@example.com", "password": "testpass"}' | jq -r '.access_token')

# 4. Create webhook
curl -X POST http://localhost:55501/api/webhooks \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://webhook.site/your-unique-id", "events": ["job.done"]}'

# 5. List
curl http://localhost:55501/api/webhooks -H "Authorization: Bearer $TOKEN"

# 6. Test (sends a ping to the URL)
curl -X POST http://localhost:55501/api/webhooks/1/test \
  -H "Authorization: Bearer $TOKEN"

# 7. Delete
curl -X DELETE http://localhost:55501/api/webhooks/1 \
  -H "Authorization: Bearer $TOKEN"
```

### Verify signature

```bash
# On the receiving end, verify HMAC:
python3 -c "
import hmac, hashlib
body = '{\"event\": \"test\", ...}'  # exact body received
secret = '...'  # the secret from DB (returned only at creation)
expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
print(f'Expected: sha256={expected}')
# Compare with X-AutoSu-Signature header
"
```

---

## 🌐 Step 7: Update frontend (optional)

### Add UI to manage webhooks

In `static/index.html`, add a "Webhooks" page or section.

In `static/app.js`, add the API calls:

```javascript
async function listWebhooks() {
  const res = await fetch('/api/webhooks', {
    headers: { 'Authorization': `Bearer ${getAccessToken()}` }
  });
  return await res.json();
}

async function createWebhook(url, events) {
  const res = await fetch('/api/webhooks', {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${getAccessToken()}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ url, events }),
  });
  return await res.json();
}

async function deleteWebhook(id) {
  await fetch(`/api/webhooks/${id}`, {
    method: 'DELETE',
    headers: { 'Authorization': `Bearer ${getAccessToken()}` }
  });
}
```

### Add i18n strings

```javascript
// In static/i18n.js
th: {
  webhooks: {
    title: "Webhooks",
    add: "➕ เพิ่ม Webhook",
    url: "URL",
    events: "เหตุการณ์",
    save: "บันทึก",
    delete: "ลบ",
    test: "ทดสอบ",
    no_webhooks: "ยังไม่มี Webhook",
  }
}
```

---

## 📚 Step 8: Update documentation

### CHANGELOG.md

```markdown
## [v1.x.y] - YYYY-MM-DD

### Added
- **Webhooks API** — `/api/webhooks` (CRUD) with HMAC-signed callbacks for `job.done` and `job.error` events
```

### ARCHITECTURE.md

Add a row to the router table:

```markdown
| `webhooks.py` | 5 | Webhook CRUD + test |
```

### OpenAPI auto-generated

The endpoint is automatically in the OpenAPI spec at `/openapi.json` and the docs at `/docs`.

### README.md (if user-facing)

```markdown
### API

| Endpoint | Method | Auth | Purpose |
|---|---|---|---|
| `/api/webhooks` | GET | Yes | List webhooks |
| `/api/webhooks` | POST | Yes | Create webhook |
| ... |
```

---

## ✅ Final checklist

- [ ] Router file created at `app/routers/<group>.py`
- [ ] DB table added to `app/db.py` (SQLite + MySQL)
- [ ] DB table created in production (manual migration if needed)
- [ ] Router registered in `app/main.py`
- [ ] Service layer created (if business logic > 10 lines)
- [ ] Auth check on every endpoint (`Depends(get_current_user)`)
- [ ] Pydantic models for request/response
- [ ] Manual test passed (create, list, update, delete)
- [ ] Frontend UI added (if user-facing)
- [ ] i18n strings added (TH + EN, + new language)
- [ ] CHANGELOG.md updated
- [ ] ARCHITECTURE.md updated
- [ ] README.md updated (if user-facing)

---

## 🛡️ Security checklist

For ANY new endpoint:

- [ ] **Auth**: `Depends(get_current_user)` (or admin variant)
- [ ] **Ownership check**: `WHERE user_id = ?` (don't let user A see user B's data)
- [ ] **Input validation**: Pydantic models with constraints (`min_length`, `max_length`, regex)
- [ ] **SQL injection**: Always use placeholders (`?` or `%s`)
- [ ] **Rate limit**: For write endpoints, add rate limit (TODO Sprint 5)
- [ ] **CORS**: Should be same-origin only (default)
- [ ] **Logging**: Log create/update/delete for audit
- [ ] **Error messages**: Don't leak internal info ("user not found" not "DB error: duplicate key")

---

## 🚨 Common gotchas

### "404 on /api/webhooks but router is registered"

Check:
1. Router imported in `main.py`
2. `app.include_router(webhooks.router)` called
3. Path matches: `/api/webhooks` not `/webhooks` (prefix)

### "Pydantic validation error 422"

Your model constraints are too strict or data is wrong. Check:
- Required fields
- `HttpUrl` validates URL format
- `min_items=1` requires at least 1 event
- `Field(..., max_length=200)` for string length

### "Database error: table doesn't exist"

- Did you add to `SCHEMA_SQL_SQLITE` AND `SCHEMA_SQL_MYSQL`?
- Did you call `init_schema()` on startup? (it should run automatically)
- For MySQL: did you run the migration manually?

### "Webhook fires but receiver gets 401"

- Receiver's URL is wrong
- Receiver's auth header is wrong
- Receiver's firewall blocks the request

---

## Related Documents

- **ARCHITECTURE.md** — Layer architecture, router table
- **DATABASE.md** — Schema, table creation
- **GLOSSARY.md** — REST, Pydantic, FastAPI terms
- **TROUBLESHOOTING.md** — Common API issues
- **CONTRIBUTING.md** — How to submit a PR
