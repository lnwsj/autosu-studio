# 🔔 Webhooks Specification

> **Audience:** API users, integrators, anyone building automated workflows.
> **Status:** ✅ **Shipped in Sprint 5** (commit `3fc5cdb`)
> **Last updated:** 2026-08-05
> **AiSub deployment status:** The implementation remains documented for development and future rollout, but `aisub.cutdee.com` deliberately runs with `WEBHOOKS_ENABLED=false`. The production validator refuses to start when webhooks are enabled; therefore none of the examples below are an acceptance claim for the current AiSub site.

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Webhook Events](#webhook-events)
3. [Event Payloads](#event-payloads)
4. [HMAC Signature Verification](#hmac-signature-verification)
5. [Retry Policy](#retry-policy)
6. [Managing Webhooks](#managing-webhooks)
7. [Testing Webhooks](#testing-webhooks)
8. [Best Practices](#best-practices)
9. [Examples](#examples)

---

## Overview

Webhooks allow your application to receive **real-time HTTP callbacks** when events happen in AutoSu Studio (e.g., a job completes, a job fails).

### Why webhooks instead of polling?

- **Real-time** — no polling lag; trigger fires within ~50 ms of the state change
- **Efficient** — 1 callback vs 60 polls/min
- **Reliable** — automatic retry with exponential backoff
- **Standard** — works with any HTTPS endpoint
- **Signed** — HMAC-SHA256 so you know it really came from us

### Use cases

- **CI/CD:** Trigger next pipeline stage when job done
- **Notifications:** Send email/SMS/LINE when user's job completes
- **Analytics:** Push events to Segment / Mixpanel
- **Storage:** Auto-copy output to S3 when job done
- **Approval workflow:** Notify reviewer when job is ready

---

## Webhook Events

### Currently shipped (5)

| Event | When | Fires from |
|---|---|---|
| `job.created`   | Job enqueued (after upload + complete). | `app/routers/uploads.py`, `app/routers/normalize.py` |
| `job.started`   | Worker claims job (pending → running). | `app/services/job_service.py::claim_pending_job` |
| `job.done`      | Engine finished successfully. | `app/services/job_service.py::complete_job` |
| `job.error`     | Engine failed (with error message). | `app/services/job_service.py::fail_job` |
| `job.cancelled` | User cancelled the job. | `app/services/job_service.py::cancel_job` |

### Synthetic (test only)

| Event | When |
|---|---|
| `webhook.ping` | Triggered by `POST /api/me/webhooks/{id}/test`. Has no `job` object — payload is `{event, delivered_at, message}`. |

### Future (Sprint 6+)

- `job.progress` — every 10% increment (currently delivered via WebSocket, not webhook)
- `job.deleted` — manual delete
- `token.created` / `token.revoked` — PAT lifecycle
- `user.created` / `user.deleted` — account events

---

## Event Payloads

### Common envelope

Every webhook delivery has the same top-level structure:

```json
{
  "event": "job.done",
  "delivered_at": "2026-08-05T14:23:45.123456+00:00",
  "job": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "user_id": 158,
    "mode": "autosu_only",
    "status": "done",
    "input_filename": "my_video.mp4",
    "input_size": 12345678,
    "progress_pct": 100,
    "error": "",
    "output_paths": [".../my_video.autosu.mp4", ".../my_video.autosu.srt", ".../my_video.autosu.ass"],
    "total_outputs": 3,
    "total_output_bytes": 8765432,
    "created_at": "2026-08-05T14:20:00.000000+00:00",
    "finished_at": "2026-08-05T14:23:45.000000+00:00"
  }
}
```

> Note: the `job` object is the actual row from the `jobs` table — same
> fields you'd get from `GET /api/jobs/{id}`. See
> [`app/services/job_service.py::_build_payload`](../app/services/webhook_service.py)
> for the exact mapping.

### `job.created`

```json
{
  "event": "job.created",
  "delivered_at": "2026-08-05T14:20:00.000Z",
  "job": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "user_id": 158,
    "mode": "autosu_only",
    "status": "pending",
    "input_filename": "my_video.mp4",
    "input_size": 12345678,
    "progress_pct": 0,
    "created_at": "2026-08-05T14:20:00.000Z"
  }
}
```

### `job.started`

```json
{
  "event": "job.started",
  "delivered_at": "2026-08-05T14:20:05.000Z",
  "job": {
    "id": "550e8400-...",
    "status": "running",
    "started_at": "2026-08-05T14:20:05.000Z",
    "progress_pct": 0
  }
}
```

### `job.done`

```json
{
  "event": "job.done",
  "delivered_at": "2026-08-05T14:23:45.000Z",
  "job": {
    "id": "550e8400-...",
    "status": "done",
    "progress_pct": 100,
    "input_filename": "my_video.mp4",
    "input_size": 12345678,
    "output_paths": [
      "/data/outputs/158/550e8400.../my_video.autosu.mp4",
      "/data/outputs/158/550e8400.../my_video.autosu.srt",
      "/data/outputs/158/550e8400.../my_video.autosu.ass"
    ],
    "total_outputs": 3,
    "total_output_bytes": 8765432,
    "finished_at": "2026-08-05T14:23:45.000Z"
  }
}
```

> 📥 **Download URLs**: paths are server-local. Construct a download URL via:
> ```
> GET {API_BASE}/api/jobs/{job_id}/download          # single MP4
> GET {API_BASE}/api/jobs/{job_id}/output/{name}     # specific file
> ```

### `job.error`

```json
{
  "event": "job.error",
  "delivered_at": "2026-08-05T14:23:45.000Z",
  "job": {
    "id": "550e8400-...",
    "status": "error",
    "progress_pct": 65,
    "error": "ffmpeg returned non-zero: Format not recognised",
    "finished_at": "2026-08-05T14:23:45.000Z"
  }
}
```

### `job.cancelled`

```json
{
  "event": "job.cancelled",
  "delivered_at": "2026-08-05T14:23:45.000Z",
  "job": {
    "id": "550e8400-...",
    "status": "cancelled",
    "error": "Cancelled by user",
    "finished_at": "2026-08-05T14:23:45.000Z"
  }
}
```

### `webhook.ping` (test)

```json
{
  "event": "webhook.ping",
  "delivered_at": "2026-08-05T14:23:45.000Z",
  "message": "This is a test delivery from AutoSu Studio."
}
```

No `job` field — use this to verify your endpoint can receive and verify
signed deliveries before going live.

---

## HMAC Signature Verification

### Why sign?

To verify the webhook is from AutoSu Studio (not an attacker spoofing
the request from your network).

### How it works

1. When you create a webhook, AutoSu Studio generates a **secret** (43 url-safe random chars, prefixed `whsec_`).
2. On each event, AutoSu Studio signs the body with HMAC-SHA256:
   ```
   signature = HMAC-SHA256(secret_string, raw_request_body_bytes)
   ```
3. Signature is sent in header: `X-AutoSu-Signature: sha256=<hex>`
4. Your endpoint verifies the signature **before** trusting the payload.

### Headers sent on every delivery

```
POST /your-webhook-url HTTP/1.1
Content-Type: application/json
User-Agent: AutoSu-Webhooks/1.0
X-AutoSu-Event: job.done
X-AutoSu-Delivery: 5a3b1c7e8f9d0a1b2c3d4e5f6789abcd   # UUID per attempt
X-AutoSu-Signature: sha256=1b4f0e8d7c6b5a4938273645... # HMAC of body
X-AutoSu-Timestamp: 1722979893                          # Unix epoch seconds
```

> ⚠️ **The signed body is the raw bytes off the socket.** Do not
> re-serialize JSON before hashing — key order, whitespace, and
> unicode escapes will differ and verification will fail.

### Verify (Python example)

```python
import hashlib
import hmac

WEBHOOK_SECRET = "whsec_..."  # from create response

def verify_autosu_signature(secret: str, raw_body: bytes, sig_header: str) -> bool:
    if not sig_header or not sig_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, sig_header)

# In your handler:
raw = request.get_data()  # bytes — Flask, use request.body in FastAPI
sig = request.headers.get("X-AutoSu-Signature", "")
if not verify_autosu_signature(WEBHOOK_SECRET, raw, sig):
    abort(401, "Invalid signature")
```

### Verify (Node.js example)

```javascript
const crypto = require('crypto');
const express = require('express');
const app = express();

// IMPORTANT: raw body parser for the webhook route (BEFORE json middleware)
app.use('/webhook/autosu', express.raw({ type: '*/*' }));

const SECRET = process.env.AUTOSU_WEBHOOK_SECRET;

app.post('/webhook/autosu', (req, res) => {
  const sig = req.headers['x-autosu-signature'] || '';
  if (!sig.startsWith('sha256=')) return res.status(400).send('bad sig format');

  const raw = req.body; // Buffer (because of express.raw above)
  const expected = 'sha256=' + crypto
    .createHmac('sha256', SECRET)
    .update(raw)
    .digest('hex');

  if (!crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(sig))) {
    return res.status(401).send('Invalid signature');
  }

  const event = JSON.parse(raw.toString());
  // ... handle event.event ...
  res.status(200).send();
});
```

### Verify (Go example)

```go
import (
    "crypto/hmac"
    "crypto/sha256"
    "crypto/subtle"
    "encoding/hex"
    "io"
    "net/http"
    "strings"
)

func verify(secret string, body []byte, sig string) bool {
    if !strings.HasPrefix(sig, "sha256=") {
        return false
    }
    mac := hmac.New(sha256.New, []byte(secret))
    mac.Write(body)
    expected := "sha256=" + hex.EncodeToString(mac.Sum(nil))
    return subtle.ConstantTimeCompare([]byte(expected), []byte(sig)) == 1
}

func handle(w http.ResponseWriter, r *http.Request) {
    body, _ := io.ReadAll(r.Body)
    sig := r.Header.Get("X-AutoSu-Signature")
    if !verify(os.Getenv("AUTOSU_WEBHOOK_SECRET"), body, sig) {
        http.Error(w, "bad sig", http.StatusUnauthorized); return
    }
    // ... handle event ...
}
```

### Verify (PHP example)

```php
$secret = getenv('AUTOSU_WEBHOOK_SECRET');
$body   = file_get_contents('php://input');
$sig    = $_SERVER['HTTP_X_AUTOSU_SIGNATURE'] ?? '';

if (!str_starts_with($sig, 'sha256=')) { http_response_code(401); exit; }
$expected = 'sha256=' . hash_hmac('sha256', $body, $secret);
if (!hash_equals($expected, $sig))      { http_response_code(401); exit; }

$event = json_decode($body, true);
// ... handle ...
echo '{"ok":true}';
```

### Timestamp verification (replay protection)

To prevent replay attacks, also verify the `X-AutoSu-Timestamp` (Unix epoch seconds):

```python
import time
ts_str = request.headers.get("X-AutoSu-Timestamp")
ts = int(ts_str)
if abs(time.time() - ts) > 300:  # 5-minute window
    abort(401, "Timestamp too old (replay?)")
```

### Why timing-safe comparison?

`hmac.compare_digest()` (Python), `crypto.timingSafeEqual()` (Node), `subtle.ConstantTimeCompare` (Go), and `hash_equals()` (PHP ≥ 7.0) prevent **timing attacks** where an attacker measures how long comparison takes to guess the signature byte-by-byte.

❌ **NEVER** use `==` for signature comparison!

### Idempotency

Every delivery has a unique `X-AutoSu-Delivery` UUID. Your handler should be **idempotent** — the same event may be retried (different delivery ID each time, same event). Track delivery IDs you've already processed:

```python
if redis.exists(f"wh:autosu:{delivery_id}"):
    return {"ok": True, "dedup": True}
redis.setex(f"wh:autosu:{delivery_id}", 86400, "1")  # remember 24h
```

---

## Retry Policy

### When do we retry?

We retry if:
- ✅ Your endpoint returns **5xx** (server error)
- ✅ **Timeout** (>10s by default; tune via `APP_WEBHOOK_TIMEOUT_SEC` env)
- ✅ **Network error** (DNS failure, connection refused, TCP reset)

We **don't** retry if:
- ❌ **2xx** response — success, stop
- ❌ **4xx** response (except 408 Request Timeout, 429 Too Many Requests) — permanent, fix your endpoint
- ❌ Your endpoint is unreachable for the entire retry budget

### Retry schedule

Exponential backoff (env-tunable via `APP_WEBHOOK_BACKOFF_BASE_SEC` and `APP_WEBHOOK_MAX_RETRIES`):

| Attempt | Delay before | Total time elapsed |
|---|---|---|
| 1 | (immediate) | 0s |
| 2 | 1.0s | ~1s |
| 3 | 2.0s | ~3s |
| 4 | 4.0s | ~7s |

After 3 retries (4 total attempts), the delivery is marked as **failed** and logged in `webhook_deliveries`. We do **not** currently offer manual replay — if you need a delivery we couldn't make, re-trigger the event by re-queuing the job via `POST /api/jobs/{id}/rerun`.

> **Why only 3 retries?** Our backend runs in-process and is single-worker
> by default. Long retry tails would tie up worker threads and starve
> the job queue. For higher delivery guarantees, plan to deploy with
> Redis pub/sub + a dedicated delivery worker (see
> [ADR-007](adr/007-in-process-pubsub-not-redis.md)).

### Per-attempt audit log

Every attempt — success or failure — is recorded in `webhook_deliveries` (last 100 per webhook). View via:

```bash
GET /api/me/webhooks/{id}/deliveries?limit=50
```

```json
[
  {
    "id": 4321,
    "event_type": "job.done",
    "job_id": "550e8400-...",
    "status_code": 200,
    "attempt": 1,
    "error": "",
    "delivered_at": "2026-08-05T14:23:45.500Z",
    "created_at": "2026-08-05T14:23:45.460Z"
  },
  {
    "id": 4320,
    "event_type": "job.done",
    "job_id": "550e8400-...",
    "status_code": 502,
    "attempt": 3,
    "error": "http 502",
    "delivered_at": "",
    "created_at": "2026-08-05T14:23:45.480Z"
  }
]
```

The parent webhook's `last_triggered_at` and `last_status` columns reflect the most recent attempt — handy for at-a-glance health checks.

---

## Managing Webhooks

All endpoints require JWT (`Authorization: Bearer <jwt>`) or PAT (`Authorization: Bearer asu_<43+ chars>`).

### Create a webhook

```bash
curl -X POST https://freesub.cutdee.com/api/me/webhooks \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://your-app.com/webhooks/autosu",
    "events": ["job.done", "job.error"],
    "description": "Production pipeline integration"
  }'
```

**Response (201):**

```json
{
  "id": 1,
  "url": "https://your-app.com/webhooks/autosu",
  "events": ["job.done", "job.error"],
  "active": true,
  "description": "Production pipeline integration",
  "created_at": "2026-08-05T14:00:00.000Z",
  "last_triggered_at": "",
  "last_status": 0,
  "secret": "whsec_Tj7dXm9pK3sLqY2bZc4fG6hN1vR5wA8e"
}
```

> ⚠️ **Save the `secret`!** It's only shown in the create response.
> Store it in env vars / secrets manager. There is no way to retrieve
> it later — you'll have to revoke and re-create if you lose it.

Use `events: "*"` (or `["*"]`) to subscribe to all events.

### List webhooks

```bash
curl https://freesub.cutdee.com/api/me/webhooks \
  -H "Authorization: Bearer $TOKEN"
```

The list response never includes `secret`.

### View one

```bash
curl https://freesub.cutdee.com/api/me/webhooks/1 \
  -H "Authorization: Bearer $TOKEN"
```

### Update a webhook

```bash
curl -X PATCH https://freesub.cutdee.com/api/me/webhooks/1 \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"active": false, "events": ["job.done"]}'
```

All fields optional: `url`, `events`, `active`, `description`.

### Delete a webhook

```bash
curl -X DELETE https://freesub.cutdee.com/api/me/webhooks/1 \
  -H "Authorization: Bearer $TOKEN"
```

Cascades to all `webhook_deliveries` rows for this webhook.

### Test a webhook

```bash
curl -X POST https://freesub.cutdee.com/api/me/webhooks/1/test \
  -H "Authorization: Bearer $TOKEN"
```

Asynchronous — returns `202` immediately. Fires a `webhook.ping` event;
check `GET /api/me/webhooks/1/deliveries` in a few seconds for the result.

---

## Testing Webhooks

### Local development

Use a tunnel to receive webhooks locally:

```bash
# Option 1: ngrok
ngrok http 8080
# Use the https URL it gives you

# Option 2: smee.io (free, no signup)
curl -X POST https://smee.io/new
# Returns: https://smee.io/abc123

# Option 3: webhook.site
# Open https://webhook.site, copy the URL
```

### Production endpoint (Python + FastAPI)

```python
from fastapi import FastAPI, Header, HTTPException, Request
import hmac, hashlib

app = FastAPI()
WEBHOOK_SECRET = "whsec_..."  # from create response

@app.post("/webhook/autosu")
async def handle(
    request: Request,
    x_autosu_signature: str = Header(...),
    x_autosu_delivery: str = Header(...),
    x_autosu_event: str = Header(...),
):
    body = await request.body()
    expected = "sha256=" + hmac.new(
        WEBHOOK_SECRET.encode(), body, hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, x_autosu_signature):
        raise HTTPException(401, "Invalid signature")
    
    event = await request.json()
    if event["event"] == "job.done":
        # Trigger your downstream pipeline
        ...
    return {"ok": True}
```

---

## Best Practices

### For receivers

1. **Respond fast** — < 5s. Return 200/202 immediately, process async.
2. **Verify signatures** — always. Never trust unauthenticated webhooks.
3. **Be idempotent** — use `X-AutoSu-Delivery` to dedupe.
4. **Handle retries** — expect the same event 2-3 times.
5. **Log everything** — for debugging failed deliveries.
6. **Use HTTPS** — never HTTP for webhooks.
7. **Monitor** — alert on high failure rates via `GET /api/me/webhooks/{id}/deliveries`.
8. **Filter events** — subscribe to only what you need (e.g. `["job.done"]`) to reduce noise.

### For senders (us)

1. **Sign all webhooks** — HMAC-SHA256.
2. **Include timestamp** — Unix epoch, for replay protection.
3. **Retry on transient failure** — with exponential backoff.
4. **Don't block** — fire-and-forget (background thread per delivery).
5. **Audit every attempt** — `webhook_deliveries` table, last 100 per webhook.
6. **Document events** — this spec.

---

## Examples

### CI/CD: trigger next stage when job done

```yaml
# .github/workflows/autosu-pipeline.yml
name: Video Pipeline
on:
  repository_dispatch:
    types: [autosu_job_done]

jobs:
  next-stage:
    runs-on: ubuntu-latest
    steps:
      - name: Download output
        run: |
          curl -L -o output.mp4 \
            "https://freesub.cutdee.com/api/jobs/${{ github.event.client_payload.job_id }}/output/my_video.autosu.mp4" \
            -H "Authorization: Bearer ${{ secrets.AUTOSU_PAT }}"
      
      - name: Upload to S3
        run: aws s3 cp output.mp4 s3://my-bucket/
      
      - name: Notify Slack
        run: |
          curl -X POST ${{ secrets.SLACK_WEBHOOK }} \
            -d '{"text": "Video processed: '${{ github.event.client_payload.job_id }}'"}'
```

### Email notification when job done

```python
@app.post("/webhook/autosu")
async def handle(request: Request, ...):
    # ... verify signature ...
    event = await request.json()
    if event["event"] == "job.done":
        job = event["job"]
        await send_email(
            to=user.email,
            subject="✅ Your video is ready!",
            body=f"""
            <h1>Hi {user.name}!</h1>
            <p>Your video is ready:</p>
            <p><a href="https://freesub.cutdee.com/jobs/{job['id']}">View & Download</a></p>
            """,
        )
    return {"ok": True}
```

### Slack notification on error

```python
@app.post("/webhook/autosu")
async def handle(request: Request, ...):
    # ... verify signature ...
    event = await request.json()
    if event["event"] == "job.error":
        await slack_post(
            channel="#autosu-errors",
            text=f"❌ Job `{event['job']['id']}` failed: {event['job']['error']}",
        )
    return {"ok": True}
```

### Auto-upload to YouTube on job.done (n8n-style)

1. In AutoSu, create a webhook subscribed to `job.done` only.
2. In your backend, when you receive `job.done`:
   - Hit `GET /api/jobs/{job_id}/output/{filename}` to download the MP4.
   - Upload to YouTube via their Data API.
   - Store the video ID back to your DB.

```python
if event["event"] == "job.done":
    job_id = event["job"]["id"]
    filename = Path(event["job"]["input_filename"]).stem + ".autosu.mp4"
    download_url = f"{API_BASE}/api/jobs/{job_id}/output/{filename}"
    video_bytes = requests.get(download_url, headers={"Authorization": f"Bearer {TOKEN}"}).content
    upload_to_youtube(video_bytes, title=event["job"]["input_filename"])
```

### n8n setup

1. Create a **Webhook** node in n8n (POST).
2. Copy the **Production URL**.
3. Paste into AutoSu's "+ New Webhook" form.
4. Click **Test** — n8n receives the `webhook.ping` event.
5. Add a **Crypto** node: `HMAC SHA-256` with the webhook secret as the
   secret and the raw request body as the value.
6. Compare against the `X-AutoSu-Signature` header (strip the `sha256=` prefix).
7. Route based on the `event` field — n8n has a built-in **Switch** node.

---

## Status Codes

### What we expect from your endpoint

| Your response | What we do |
|---|---|
| **200, 201, 202, 204** | Success, no retry |
| **408 Request Timeout** | Temporary failure, retry |
| **429 Too Many Requests** | Temporary failure, retry |
| **Other 4xx** (400, 401, 403, 404, 410, …) | Permanent failure, no retry (fix your endpoint) |
| **5xx** | Server error, retry |
| **Network error / timeout (>10s)** | Retry |

### Tip: Return 202 for async

If your handler does heavy work, return `202` immediately and process in background:

```python
@app.post("/webhook")
async def handle():
    # Verify sig
    verify_sig(request)
    # Queue for async processing
    await queue.put(await request.json())
    # Ack immediately
    return Response(status_code=202)
```

---

## Operational notes

- **Delivery is in-process.** Currently, delivery threads are bound to
  the worker that received the state change. If we run multiple uvicorn
  workers in the future, deliveries will be load-balanced across them.
  For high-throughput scenarios, plan to swap the in-process dispatch
  for Redis pub/sub (see [ADR-007](adr/007-in-process-pubsub-not-redis.md)).
- **Rate limit at the receiver.** We send at most 4 attempts per event
  (initial + 3 retries). 1000 jobs shouldn't generate more than ~4000
  HTTP calls in 30 seconds. Make sure your endpoint can handle that, or
  use a queue (see the 202 trick above).
- **HTTPS required.** We do not allow `http://` URLs in production
  to protect against eavesdropping of the signature. Localhost is
  allowed for testing with ngrok/smee/etc.
- **No SSRF protection on local URLs.** We don't block `127.0.0.1`,
  `localhost`, or RFC1918 ranges. If your webhook URL is internal,
  ensure your own network policy allows it.
- **No manual replay endpoint** in v1. If you need a missed event,
  re-queue the job via `POST /api/jobs/{id}/rerun`.

---

## Versioning

- This is **Webhooks v1** — payload schema is stable.
- Future breaking changes will be communicated via:
  - A new `X-AutoSu-Webhook-Version` header (added before any breaking change)
  - The CHANGELOG.md entry
  - At least 60 days of overlap (old + new versions both delivered)
- Watch the GitHub releases page for announcements.

---

## Related Documents

- **[API.md](API.md)** — full REST API reference (auto-generated via Swagger)
- **[SECURITY_AUDIT.md](SECURITY_AUDIT.md)** — signature verification details
- **[RECIPES/add-router.md](RECIPES/add-router.md)** — how to add the webhooks API
- **[adr/](../adr/)** — architectural decisions (in-process worker, dual DB, etc.)
