# 🔔 Webhooks Specification

> **Audience:** API users, integrators, anyone building automated workflows.
> **Status:** 🚧 **Sprint 5 feature** (not yet implemented)
> **Last updated:** 2026-08-05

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

- **Real-time** — no 1-second polling lag
- **Efficient** — 1 callback vs 60 polls/min
- **Reliable** — no missed events (with retries)
- **Standard** — works with any HTTP endpoint

### Use cases

- **CI/CD:** Trigger next pipeline stage when job done
- **Notifications:** Send email/SMS when user's job completes
- **Analytics:** Push events to your analytics platform
- **Storage:** Copy output to S3 when job done
- **Approval workflow:** Notify reviewer when job is ready

---

## Webhook Events

### Currently planned

| Event | When | Payload includes |
|---|---|---|
| `job.created` | Job submitted | `job_id`, `user_id`, `filename` |
| `job.started` | Worker starts processing | `job_id`, `started_at` |
| `job.progress` | Progress update (10% increments) | `job_id`, `progress_pct`, `progress_msg` |
| `job.done` | Job completed successfully | `job_id`, `output_urls`, `duration_sec` |
| `job.error` | Job failed | `job_id`, `error`, `failed_at` |
| `job.cancelled` | User cancelled | `job_id`, `cancelled_at` |
| `user.created` | New user signup | `user_id`, `email` |
| `user.deleted` | User deleted account | `user_id` |

### Future (Sprint 6+)

- `job.deleted` — manual delete
- `token.created` / `token.revoked` — PAT lifecycle
- `webhook.test` — manual test

---

## Event Payloads

### Common envelope

Every webhook has the same structure:

```json
{
  "event": "job.done",
  "timestamp": "2026-08-05T14:23:45.123Z",
  "delivery_id": "del_abc123def456",
  "data": {
    // Event-specific payload (see below)
  }
}
```

### `job.created`

```json
{
  "event": "job.created",
  "timestamp": "2026-08-05T14:20:00.000Z",
  "delivery_id": "del_001",
  "data": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "user_id": 158,
    "filename": "my_video.mp4",
    "size_bytes": 12345678,
    "settings": {
      "model_name": "pathumma",
      "template_id": "yellow_pop"
    }
  }
}
```

### `job.started`

```json
{
  "event": "job.started",
  "timestamp": "2026-08-05T14:20:05.000Z",
  "delivery_id": "del_002",
  "data": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "started_at": "2026-08-05T14:20:05.000Z"
  }
}
```

### `job.progress`

```json
{
  "event": "job.progress",
  "timestamp": "2026-08-05T14:20:30.000Z",
  "delivery_id": "del_003",
  "data": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "progress_pct": 30,
    "progress_msg": "ASR in progress..."
  }
}
```

### `job.done`

```json
{
  "event": "job.done",
  "timestamp": "2026-08-05T14:21:00.000Z",
  "delivery_id": "del_004",
  "data": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "done",
    "duration_sec": 60,
    "output_files": [
      {
        "filename": "my_video.autosu.mp4",
        "size_bytes": 8765432,
        "url": "https://freesub.cutdee.com/api/jobs/550e8400.../download/my_video.autosu.mp4"
      },
      {
        "filename": "my_video.autosu.srt",
        "size_bytes": 1234,
        "url": "https://freesub.cutdee.com/api/jobs/550e8400.../download/my_video.autosu.srt"
      },
      {
        "filename": "my_video.autosu.ass",
        "size_bytes": 2345,
        "url": "https://freesub.cutdee.com/api/jobs/550e8400.../download/my_video.autosu.ass"
      }
    ]
  }
}
```

### `job.error`

```json
{
  "event": "job.error",
  "timestamp": "2026-08-05T14:21:00.000Z",
  "delivery_id": "del_005",
  "data": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "error": "ffmpeg returned non-zero: Format not recognised",
    "failed_at": "2026-08-05T14:21:00.000Z"
  }
}
```

### `user.created` (future)

```json
{
  "event": "user.created",
  "timestamp": "2026-08-05T14:00:00.000Z",
  "delivery_id": "del_010",
  "data": {
    "user_id": 200,
    "email": "newuser@example.com",
    "created_at": "2026-08-05T14:00:00.000Z"
  }
}
```

---

## HMAC Signature Verification

### Why sign?

To verify the webhook is from AutoSu Studio (not an attacker).

### How it works

1. AutoSu Studio generates a **secret** per webhook (`whsec_...`)
2. On each event, AutoSu Studio signs the body with HMAC-SHA256:
   ```
   signature = HMAC-SHA256(secret, body)
   ```
3. Signature is sent in header: `X-AutoSu-Signature: sha256=abc123...`
4. Your endpoint verifies the signature

### Headers sent

```
POST /your-webhook-url HTTP/1.1
Content-Type: application/json
User-Agent: AutoSu-Webhook/1.0
X-AutoSu-Event: job.done
X-AutoSu-Delivery: del_abc123def456
X-AutoSu-Signature: sha256=abc123def456...
X-AutoSu-Timestamp: 2026-08-05T14:21:00.000Z
```

### Verify (Python example)

```python
import hmac
import hashlib
from flask import request, abort

@app.route("/webhook/autosu", methods=["POST"])
def handle_webhook():
    # 1. Get signature from header
    signature = request.headers.get("X-AutoSu-Signature", "")
    if not signature.startswith("sha256="):
        abort(400, "Invalid signature format")
    
    received_sig = signature.split("=", 1)[1]
    
    # 2. Get raw body (not parsed JSON)
    body = request.get_data()
    
    # 3. Get your webhook secret (from DB / config)
    secret = "whsec_..."  # Set when you created the webhook
    
    # 4. Compute expected signature
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha256
    ).hexdigest()
    
    # 5. Compare (constant time!)
    if not hmac.compare_digest(received_sig, expected_sig):
        abort(401, "Invalid signature")
    
    # 6. Parse JSON and process
    event = request.get_json()
    
    if event["event"] == "job.done":
        handle_job_done(event["data"])
    elif event["event"] == "job.error":
        handle_job_error(event["data"])
    
    # 7. Return 200 (or 202 for async)
    return "", 200
```

### Verify (Node.js example)

```javascript
const crypto = require('crypto');
const express = require('express');

const app = express();

// IMPORTANT: raw body for signature verification
app.post('/webhook/autosu', 
  express.raw({ type: 'application/json' }),
  (req, res) => {
    const signature = req.headers['x-autosu-signature'];
    if (!signature || !signature.startsWith('sha256=')) {
      return res.status(400).send('Invalid signature format');
    }
    
    const receivedSig = signature.split('=')[1];
    const body = req.body;  // Buffer (raw)
    const secret = process.env.AUTOSU_WEBHOOK_SECRET;
    
    const expectedSig = crypto
      .createHmac('sha256', secret)
      .update(body)
      .digest('hex');
    
    if (!crypto.timingSafeEqual(
      Buffer.from(receivedSig),
      Buffer.from(expectedSig)
    )) {
      return res.status(401).send('Invalid signature');
    }
    
    const event = JSON.parse(body.toString());
    
    if (event.event === 'job.done') {
      handleJobDone(event.data);
    } else if (event.event === 'job.error') {
      handleJobError(event.data);
    }
    
    res.status(200).send();
  }
);
```

### Timestamp verification (replay protection)

To prevent replay attacks, also verify the timestamp:

```python
import time

# Get timestamp from header
timestamp = request.headers.get("X-AutoSu-Timestamp")  # ISO 8601
event_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
now = datetime.now(timezone.utc)

# Reject if older than 5 minutes
if (now - event_time).total_seconds() > 300:
    abort(401, "Timestamp too old")
```

### Why timing-safe comparison?

`hmac.compare_digest()` (Python) and `crypto.timingSafeEqual()` (Node) prevent **timing attacks** where an attacker measures how long comparison takes to guess the signature byte-by-byte.

❌ **NEVER** use `==` for signature comparison!

---

## Retry Policy

### When do we retry?

We retry if:
- ✅ Your endpoint returns 5xx (server error)
- ✅ Timeout (>10s)
- ✅ Network error (DNS, connection refused)

We **don't** retry if:
- ❌ 4xx response (except 408, 429)
- ❌ Invalid signature (you should fix this, not us retry)
- ❌ Malformed JSON (your bug)

### Retry schedule

Exponential backoff:

| Attempt | Delay | Total time |
|---|---|---|
| 1 | (initial) | 0s |
| 2 | 30s | 30s |
| 3 | 5 min | 5.5 min |
| 4 | 30 min | 36 min |
| 5 | 2 hours | 2.5 hours |
| 6 | 8 hours | 10.5 hours |
| 7 | 24 hours | 34.5 hours |
| 8 | (final) | 34.5 hours |

After 8 attempts, the webhook is marked as **failed** and we stop trying.

### Manual replay

If you missed a delivery (e.g., your endpoint was down for hours):

```bash
# List failed deliveries
curl https://freesub.cutdee.com/api/webhooks/deliveries?status=failed \
  -H "Authorization: Bearer <pat>"

# Replay
curl -X POST https://freesub.cutdee.com/api/webhooks/deliveries/del_001/replay \
  -H "Authorization: Bearer <pat>"
```

### Idempotency

We include a unique `delivery_id` per delivery. Your handler should be **idempotent** (safe to process the same delivery multiple times):

```python
# Use delivery_id to dedupe
delivery_id = event["delivery_id"]

if redis.exists(f"webhook:processed:{delivery_id}"):
    return  # Already processed

# Process
handle_event(event)

# Mark as processed
redis.setex(f"webhook:processed:{delivery_id}", 86400, "1")
```

---

## Managing Webhooks

### Create a webhook

```bash
curl -X POST https://freesub.cutdee.com/api/webhooks \
  -H "Authorization: Bearer <pat>" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://your-app.com/webhooks/autosu",
    "events": ["job.done", "job.error"]
  }'
```

**Response:**

```json
{
  "id": 1,
  "url": "https://your-app.com/webhooks/autosu",
  "events": ["job.done", "job.error"],
  "secret": "whsec_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
  "created_at": "2026-08-05T14:00:00.000Z",
  "last_triggered_at": null
}
```

> ⚠️ **Save the `secret`!** It's only shown once. Store it securely (env var, secret manager).

### List webhooks

```bash
curl https://freesub.cutdee.com/api/webhooks \
  -H "Authorization: Bearer <pat>"
```

### Update a webhook

```bash
curl -X PATCH https://freesub.cutdee.com/api/webhooks/1 \
  -H "Authorization: Bearer <pat>" \
  -H "Content-Type: application/json" \
  -d '{
    "events": ["job.done", "job.error", "job.started"]
  }'
```

### Delete a webhook

```bash
curl -X DELETE https://freesub.cutdee.com/api/webhooks/1 \
  -H "Authorization: Bearer <pat>"
```

### Test a webhook

```bash
curl -X POST https://freesub.cutdee.com/api/webhooks/1/test \
  -H "Authorization: Bearer <pat>"
```

Sends a `webhook.test` event to your URL.

---

## Testing Webhooks

### Local development

Use a tunnel to receive webhooks locally:

```bash
# Option 1: ngrok
ngrok http 8080
# Copy the https URL: https://abc123.ngrok.io

# Option 2: smee.io (free, no signup)
curl -X POST https://smee.io/new
# Returns URL: https://smee.io/abc123

# Option 3: webhook.site (web UI)
# Open https://webhook.site, copy URL
```

### Test endpoint (Python)

```python
# scripts/test_webhook_receiver.py
from flask import Flask, request, jsonify
import hmac
import hashlib
import json

app = Flask(__name__)

# In production, load from env / secret store
WEBHOOK_SECRET = "whsec_..."

@app.route("/webhook", methods=["POST"])
def webhook():
    # 1. Verify signature
    sig_header = request.headers.get("X-AutoSu-Signature", "")
    if not sig_header.startswith("sha256="):
        return jsonify({"error": "bad sig"}), 400
    
    received = sig_header.split("=", 1)[1]
    body = request.get_data()
    
    expected = hmac.new(
        WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256
    ).hexdigest()
    
    if not hmac.compare_digest(received, expected):
        return jsonify({"error": "invalid sig"}), 401
    
    # 2. Parse event
    event = json.loads(body)
    print(f"[{event['timestamp']}] {event['event']}: {event['data']}")
    
    # 3. Process
    if event["event"] == "job.done":
        download_outputs(event["data"]["job_id"])
    
    return "", 200

def download_outputs(job_id):
    # Your logic
    print(f"Downloading outputs for {job_id}")

if __name__ == "__main__":
    app.run(port=8080, debug=True)
```

### Production endpoint (Python + FastAPI)

```python
# app/routers/webhooks_receiver.py
from fastapi import FastAPI, Request, HTTPException
import hmac, hashlib, json

app = FastAPI()

@app.post("/webhook/autosu")
async def handle(request: Request):
    body = await request.body()
    sig = request.headers.get("X-AutoSu-Signature", "")
    
    if not verify_signature(body, sig, MY_SECRET):
        raise HTTPException(401, "Invalid signature")
    
    event = json.loads(body)
    # Process...
    return {"status": "ok"}

def verify_signature(body: bytes, sig_header: str, secret: str) -> bool:
    if not sig_header.startswith("sha256="):
        return False
    received = sig_header.split("=", 1)[1]
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(received, expected)
```

---

## Best Practices

### For receivers

1. **Respond fast** — < 5s. Return 200 immediately, process async.
2. **Verify signatures** — always. Never trust unauthenticated webhooks.
3. **Be idempotent** — use `delivery_id` to dedupe.
4. **Handle retries** — expect the same event 2-3 times.
5. **Log everything** — for debugging.
6. **Use HTTPS** — never HTTP for webhooks.
7. **Monitor** — alert on high failure rates.

### For senders (us)

1. **Sign all webhooks** — HMAC-SHA256.
2. **Include timestamp** — for replay protection.
3. **Retry on failure** — with backoff.
4. **Don't block** — fire-and-forget (async).
5. **Document events** — version the spec.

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
            "https://freesub.cutdee.com/api/jobs/${{ github.event.client_payload.job_id }}/download/output.mp4" \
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
# Your webhook receiver
@app.route("/webhook/autosu", methods=["POST"])
def handle():
    event = request.get_json()
    
    if event["event"] == "job.done":
        job = event["data"]
        user = get_user(job["user_id"])
        send_email(
            to=user["email"],
            subject="✅ Your video is ready!",
            body=f"""
            <h1>Hi {user['name']}!</h1>
            <p>Your video is ready:</p>
            <p><a href="https://freesub.cutdee.com/jobs/{job['job_id']}">View & Download</a></p>
            """,
        )
    
    return "", 200
```

### Slack notification on error

```python
@app.route("/webhook/autosu", methods=["POST"])
def handle():
    event = request.get_json()
    
    if event["event"] == "job.error":
        error = event["data"]
        send_slack(
            channel="#errors",
            text=f"❌ Job {error['job_id']} failed: {error['error']}",
        )
    
    return "", 200
```

### Analytics: push events to Segment

```python
@app.route("/webhook/autosu", methods=["POST"])
def handle():
    event = request.get_json()
    
    segment.track(
        user_id=f"autosu-{event['data']['user_id']}",
        event=event["event"],
        properties=event["data"],
    )
    
    return "", 200
```

---

## Status Codes

### What we expect from your endpoint

| Your response | What we do |
|---|---|
| **200, 201, 202, 204** | Success, no retry |
| **4xx (except 408, 429)** | Permanent failure, no retry (your bug) |
| **408, 429** | Temporary failure, retry |
| **5xx** | Server error, retry |
| **Timeout (>10s)** | Retry |

### Tip: Return 202 for async

If your handler does heavy work, return 202 immediately and process in background:

```python
@app.route("/webhook", methods=["POST"])
def handle():
    # Verify sig
    verify_sig(request)
    
    # Queue for async processing
    queue.put(request.get_json())
    
    return "", 202  # Accepted, will process
```

---

## Related Documents

- **[RECIPES/add-router.md](RECIPES/add-router.md)** — how to add the webhooks API
- **[SECURITY_AUDIT.md](SECURITY_AUDIT.md)** — signature verification
- **[API.md](API.md)** — full API reference
- **[GLOSSARY.md](../GLOSSARY.md)** — webhook terms
