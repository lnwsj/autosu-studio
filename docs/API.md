# 📡 API Reference

> **Audience:** Developers integrating with AutoSu Studio.
> **Last updated:** 2026-08-05 (Auto-generated from source)
> **Total endpoints:** 52

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Authentication](#authentication)
3. [Endpoints by Category](#endpoints-by-category)
4. [OpenAPI Spec](#openapi-spec)
5. [Rate Limits](#rate-limits)
6. [Error Codes](#error-codes)
7. [Examples](#examples)
8. [SDKs](#sdks)

---

## Overview

### Base URLs

| Environment | URL |
|---|---|
| **Production** | `https://freesub.cutdee.com` |
| **Dev** | `https://tt2026online-v3-dev.sj88ai.com` |
| **Local** | `http://localhost:55501` |

### Interactive docs

- **Swagger UI:** `https://freesub.cutdee.com/docs`
- **ReDoc:** `https://freesub.cutdee.com/redoc`
- **OpenAPI JSON:** `https://freesub.cutdee.com/openapi.json`

### Versioning

- Current: `v1` (implicit, no version prefix)
- Future: `/api/v2/...` (when breaking changes needed)

### Content type

- Request: `application/json` (except file uploads: `multipart/form-data`)
- Response: `application/json`

---

## Authentication

### Methods

1. **JWT Bearer** (for web UI / user sessions)
2. **Personal Access Token (PAT)** (for CLI / scripts / API)

### Bearer header

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

Or with PAT:

```
Authorization: Bearer pat_abc123def456ghi789...
```

### Public endpoints (no auth)

- `GET /healthz`
- `GET /version`
- `POST /api/auth/login`
- `POST /api/auth/register`
- `POST /api/auth/guest`
- `POST /api/auth/refresh`
- `GET /api/gallery/recent`
- `GET /api/gallery/jobs/{job_id}` (if `is_public=1`)
- `GET /api/gallery/jobs/{job_id}/download/{name}` (if `is_public=1`)
- `GET /api/preflight`
- `GET /api/autosu/templates`
- `GET /api/autosu/runtime`
- `GET /api/autosu/settings` (if no settings exist, returns default)
- `GET /api/preview/preview/{template_id}`

---

## Endpoints by Category

### Auth (8 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| POST | `/api/auth/register` | Create new user | No |
| POST | `/api/auth/login` | Login with email/password | No |
| POST | `/api/auth/guest` | Create guest user | No |
| POST | `/api/auth/refresh` | Refresh access token | No (refresh) |
| POST | `/api/auth/logout` | Revoke refresh token | Yes |
| GET | `/api/auth/me` | Get current user | Yes |
| PATCH | `/api/auth/me` | Update profile (TODO) | Yes |
| DELETE | `/api/auth/me` | Delete account (TODO) | Yes |

**Example: Login**

```bash
curl -X POST https://freesub.cutdee.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "mypassword"}'
```

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "user": {
    "id": 158,
    "email": "user@example.com",
    "display_name": "User",
    "role": "user",
    "plan": "free"
  }
}
```

### Jobs (13 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/jobs` | List user's jobs | Yes |
| POST | `/api/jobs` | Create new job (from completed upload) | Yes |
| GET | `/api/jobs/export.csv` | Export jobs as CSV | Yes |
| POST | `/api/jobs/bulk-delete` | Delete multiple jobs | Yes |
| GET | `/api/jobs/{job_id}` | Get job details | Yes |
| DELETE | `/api/jobs/{job_id}` | Delete a job | Yes |
| GET | `/api/jobs/{job_id}/cues` | Get subtitle cues | Yes |
| PUT | `/api/jobs/{job_id}/cues` | Update cues (cue editor) | Yes |
| GET | `/api/jobs/{job_id}/events` | Get event log | Yes |
| GET | `/api/jobs/{job_id}/events/stream` | SSE event stream | Yes |
| GET | `/api/jobs/{job_id}/download` | Download all outputs as ZIP | Yes |
| GET | `/api/jobs/{job_id}/output/{name}` | Download specific output | Yes |
| GET | `/api/jobs/{job_id}/export.srt` | Export as SRT | Yes |
| GET | `/api/jobs/{job_id}/export.vtt` | Export as VTT | Yes |
| POST | `/api/jobs/{job_id}/reburn` | Re-burn with new settings | Yes |
| POST | `/api/jobs/{job_id}/rerun` | Re-run from scratch | Yes |

**Example: List jobs**

```bash
curl https://freesub.cutdee.com/api/jobs?limit=20 \
  -H "Authorization: Bearer $TOKEN"
```

```json
{
  "jobs": [
    {
      "id": "550e8400-...",
      "status": "done",
      "input_filename": "my_video.mp4",
      "progress_pct": 100,
      "created_at": "2026-08-05T14:00:00.000Z",
      "is_public": false,
      "output_files": [
        {"filename": "my_video.autosu.mp4", "size_bytes": 8765432}
      ]
    }
  ]
}
```

### Uploads (4 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| POST | `/api/uploads/init` | Initialize chunked upload | Yes |
| POST | `/api/uploads/{upload_id}/chunk` | Upload a chunk | Yes |
| POST | `/api/uploads/{upload_id}/complete` | Complete upload, create job | Yes |
| DELETE | `/api/uploads/{upload_id}` | Abort upload | Yes |

**Example: Chunked upload**

```bash
# 1. Init
UPLOAD_ID=$(curl -X POST https://freesub.cutdee.com/api/uploads/init \
  -H "Authorization: Bearer $TOKEN" | jq -r '.upload_id')

# 2. Upload chunks
split -b 5M my_video.mp4 chunk_
for chunk in chunk_*; do
  curl -X POST "https://freesub.cutdee.com/api/uploads/$UPLOAD_ID/chunk" \
    -H "Authorization: Bearer $TOKEN" \
    -F "chunk=@$chunk"
done

# 3. Complete
JOB_ID=$(curl -X POST "https://freesub.cutdee.com/api/uploads/$UPLOAD_ID/complete" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "filename": "my_video.mp4",
    "settings": {
      "model_name": "pathumma",
      "language": "th",
      "template_id": "yellow_pop"
    }
  }' | jq -r '.job_id')
```

### Autosu (5 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/autosu/templates` | List 21 subtitle templates | No |
| GET | `/api/autosu/settings` | Get user settings | Yes |
| PUT | `/api/autosu/settings` | Update user settings | Yes |
| GET | `/api/autosu/runtime` | Runtime info (model, VRAM, queue) | No |
| POST | `/api/autosu/suggest-templates` | AI suggest templates (M3) | Yes |

**Example: Runtime info**

```bash
curl https://freesub.cutdee.com/api/autosu/runtime
```

```json
{
  "model_loaded": "pathumma",
  "vram_used_mb": 2337,
  "vram_total_mb": 6144,
  "vram_free_mb": 3807,
  "queue_pending": 0,
  "queue_running": 1,
  "worker_status": "running"
}
```

### Preflight (2 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/preflight` | Check VRAM/time/disk before submit | No |
| POST | `/api/preflight/warn` | Get warnings for given settings | No |

**Example: Preflight**

```bash
curl https://freesub.cutdee.com/api/preflight
```

```json
{
  "ok": true,
  "vram_free_mb": 3807,
  "vram_needed_mb": 2300,
  "estimated_time_sec": 45,
  "disk_free_gb": 150,
  "warnings": []
}
```

### Normalize (4 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/normalize/defaults` | Get default normalize settings | No |
| POST | `/api/normalize/defaults` | Update user normalize defaults | Yes |
| POST | `/api/normalize/probe` | Probe a video file | Yes |
| POST | `/api/normalize/preview` | Preview normalized audio | Yes |
| POST | `/api/normalize/run` | Apply normalize, create new job | Yes |

### Preview (1 endpoint)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/preview/preview/{template_id}` | Get 5s preview MP4 for template | No |

### Dashboard (3 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/dashboard/stats` | User stats (job count, bytes, etc.) | Yes |
| GET | `/api/dashboard/recent` | Recent jobs (last 10) | Yes |
| GET | `/api/dashboard/admin` | Admin global stats (admin only) | Yes (admin) |

### Gallery (3 endpoints, public)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/gallery/recent` | Recent public jobs | No |
| GET | `/api/gallery/jobs/{job_id}` | Get public job details | No |
| GET | `/api/gallery/jobs/{job_id}/download/{name}` | Download public output | No |

### API Tokens (3 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/api/tokens` | List user's PATs | Yes |
| POST | `/api/tokens` | Create new PAT | Yes |
| DELETE | `/api/tokens/{token_id}` | Revoke PAT | Yes |

**Example: Create PAT**

```bash
curl -X POST https://freesub.cutdee.com/api/tokens \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "my-script"}'
```

```json
{
  "id": 1,
  "name": "my-script",
  "token": "pat_abc123def456ghi789jkl012mno345pq",  // ⚠️ SHOWN ONLY ONCE
  "token_prefix": "pat_abc12345",
  "created_at": "2026-08-05T14:00:00.000Z"
}
```

### Health (3 endpoints)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/healthz` | Liveness check | No |
| GET | `/version` | Service version | No |
| GET | `/api/stats` | Service stats (uptime, request count) | No |

### WebSocket (1 endpoint)

| Method | Path | Description | Auth |
|---|---|---|---|
| WS | `/ws/jobs/{job_id}` | Real-time job progress | Yes (token via query or header) |

**Example (JavaScript):**

```javascript
const ws = new WebSocket(`wss://freesub.cutdee.com/ws/jobs/${jobId}`);

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log(`${data.pct}%: ${data.msg}`);
};

// Or with auth (recommended):
const ws = new WebSocket(`wss://freesub.cutdee.com/ws/jobs/${jobId}?token=${token}`);
```

**Frame format:**

```json
{
  "pct": 30,
  "msg": "ASR in progress...",
  "level": "info",
  "ts": "2026-08-05T14:00:30.000Z"
}
```

---

## Rate Limits

### Current (TODO Sprint 5)

| Endpoint type | Limit |
|---|---|
| Login / Register | 5 per IP per minute (TODO) |
| API reads | 100 per user per minute |
| API writes | 30 per user per minute |
| Uploads | 10 concurrent per user |
| WebSocket | 5 concurrent per user |

### How to check rate limit

Response headers (when implemented):

```
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 95
X-RateLimit-Reset: 1691234567
```

---

## Error Codes

### HTTP status codes

| Code | Meaning | When |
|---|---|---|
| 200 | OK | Success (GET, PATCH) |
| 201 | Created | Success (POST) |
| 204 | No Content | Success (DELETE) |
| 400 | Bad Request | Invalid input |
| 401 | Unauthorized | Missing/invalid token |
| 403 | Forbidden | No permission |
| 404 | Not Found | Resource doesn't exist |
| 409 | Conflict | Duplicate (e.g., email) |
| 413 | Payload Too Large | File > 500 MB |
| 422 | Unprocessable Entity | Pydantic validation error |
| 429 | Too Many Requests | Rate limit (when implemented) |
| 500 | Internal Server Error | Bug on our side |
| 502 | Bad Gateway | Upstream (FastAPI) down |
| 503 | Service Unavailable | Maintenance |

### Error response format

```json
{
  "detail": "Job not found"
}
```

Or for Pydantic validation:

```json
{
  "detail": [
    {
      "loc": ["body", "email"],
      "msg": "field required",
      "type": "value_error.missing"
    }
  ]
}
```

---

## Examples

### Full workflow (Python)

```python
import requests
import time

API = "https://freesub.cutdee.com"

# 1. Login
token = requests.post(f"{API}/api/auth/login", json={
    "email": "user@example.com",
    "password": "mypassword",
}).json()["access_token"]

headers = {"Authorization": f"Bearer {token}"}

# 2. Upload (chunked)
upload_id = requests.post(f"{API}/api/uploads/init", headers=headers).json()["upload_id"]

with open("video.mp4", "rb") as f:
    while chunk := f.read(5 * 1024 * 1024):  # 5 MB chunks
        requests.post(
            f"{API}/api/uploads/{upload_id}/chunk",
            headers=headers,
            files={"chunk": chunk},
        )

job_id = requests.post(
    f"{API}/api/uploads/{upload_id}/complete",
    headers=headers,
    json={
        "filename": "video.mp4",
        "settings": {
            "model_name": "pathumma",
            "language": "th",
            "template_id": "yellow_pop",
        },
    },
).json()["job_id"]

# 3. Poll for completion
while True:
    job = requests.get(f"{API}/api/jobs/{job_id}", headers=headers).json()
    if job["status"] in ("done", "error"):
        break
    time.sleep(2)

# 4. Download
if job["status"] == "done":
    output = requests.get(f"{API}/api/jobs/{job_id}/download").content
    with open("output.zip", "wb") as f:
        f.write(output)
```

### Using PAT (CLI)

```bash
# Set token
export AUTOSU_TOKEN="pat_abc123def456ghi789..."

# Use
curl https://freesub.cutdee.com/api/jobs \
  -H "Authorization: Bearer $AUTOSU_TOKEN"
```

### WebSocket (Python)

```python
import websockets
import asyncio
import json

async def listen():
    uri = "wss://freesub.cutdee.com/ws/jobs/abc-123"
    headers = {"Authorization": "Bearer <token>"}
    
    async with websockets.connect(uri, extra_headers=headers) as ws:
        async for message in ws:
            data = json.loads(message)
            print(f"[{data['pct']}%] {data['msg']}")

asyncio.run(listen())
```

---

## SDKs

### Official (planned)

- Python: `pip install autosu` (TODO)
- JavaScript: `npm install autosu-studio` (TODO)
- Go: `go get github.com/lnwsj/autosu-studio-go` (TODO)

### Community

None yet. Want to write one? See [CONTRIBUTING.md](../CONTRIBUTING.md).

### Generate your own

```bash
# OpenAPI codegen
npx @openapitools/openapi-generator-cli generate \
  -i https://freesub.cutdee.com/openapi.json \
  -g python \
  -o ./autosu-python-client

# Or with curl
curl https://freesub.cutdee.com/openapi.json > openapi.json
docker run --rm -v $(pwd):/out openapitools/openapi-generator-cli generate \
  -i /out/openapi.json -g python -o /out/client
```

---

## Related Documents

- **[RECIPES/add-router.md](RECIPES/add-router.md)** — how to add new endpoints
- **[ARCHITECTURE.md](../ARCHITECTURE.md)** — system overview
- **[SECURITY_AUDIT.md](SECURITY_AUDIT.md)** — auth, authz
- **[WEBHOOKS.md](WEBHOOKS.md)** — outbound webhooks (Sprint 5)
- **[GLOSSARY.md](../GLOSSARY.md)** — API terms
