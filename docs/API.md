# AiSub Studio API contract

Base URL production: `https://aisub.cutdee.com`
Authentication: `Authorization: Bearer <access-or-personal-api-token>`
Correlation: client SHOULD send `X-Request-ID`; server validates/echoes it

Tokens/passwords shown below are placeholders and must never be written to evidence.

## Public/readiness

| Method | Path | Result |
|---|---|---|
| GET | `/healthz` | DB liveness and version |
| GET | `/readyz` | readiness checks; 503 when any gate fails |
| GET | `/version` | application version |
| GET | `/api/config` | non-secret feature flags/upload limit |

## Authentication

| Method | Path | Body/notes |
|---|---|---|
| POST | `/api/auth/register` | email, display_name, password 8–128 chars |
| POST | `/api/auth/login` | email/password |
| POST | `/api/auth/refresh` | refresh_token; returns fully rotated pair |
| POST | `/api/auth/logout` | revokes one refresh token |
| GET/PATCH | `/api/auth/me` | read/update display_name |
| POST | `/api/auth/change-password` | current_password + new_password; revokes refresh tokens |

`/api/auth/guest` returns 404 in production by design.

## Upload

### Init

```http
POST /api/uploads/init
{"filename":"clip.mp4","size":1234567}
```

Response returns `upload_id`, exact `chunk_size`, `expected_chunks` and limit.

### Chunk

```http
POST /api/uploads/{upload_id}/chunk?index=0
Content-Type: application/octet-stream
Content-Length: <exact bytes>

<raw bytes>
```

Every non-final chunk must equal server chunk size; final chunk must equal remaining bytes.
Duplicate identical chunks are idempotent; conflicting bytes return 409.

### Complete

```http
POST /api/uploads/{upload_id}/complete
```

Response contains opaque metadata only: upload ID, filename, size, SHA-256 and status. It does
not create a job and does not return a server path.

## Subtitle jobs

```http
POST /api/jobs
{
  "upload_id":"<uuid>",
  "settings":{
    "model_name":"small",
    "language":"en",
    "subtitle_template_id":"yellow_pop",
    "ai_spellfix_before_burn":false
  }
}
```

Completed upload can be claimed once. Raw `input_path` is rejected.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/jobs` | owner-scoped list/filter |
| GET | `/api/jobs/{id}` | sanitized state; paths are not exposed |
| POST | `/api/jobs/{id}/cancel` | pending/running → cancelled |
| DELETE | `/api/jobs/{id}` | terminal job only |
| POST | `/api/jobs/{id}/rerun` | queue from retained input |
| GET | `/api/jobs/{id}/events` | owner-scoped event history |
| GET | `/api/jobs/{id}/input` | stream retained input |
| GET | `/api/jobs/{id}/output/{name}` | stream one allowlisted output |
| GET | `/api/jobs/{id}/download` | one output or generated ZIP |
| GET/PUT | `/api/jobs/{id}/cues` | read/update SRT cues |
| GET | `/api/jobs/{id}/export.srt` | subtitle export |
| GET | `/api/jobs/{id}/export.vtt` | subtitle export |

`POST /api/jobs/{id}/reburn` intentionally returns 501 until cue-preserving burn is real.

## Normalize

All routes take `upload_id`, never filesystem paths.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/normalize/defaults` | current managed defaults |
| POST | `/api/normalize/defaults` | admin only |
| POST | `/api/normalize/probe` | media metadata |
| POST | `/api/normalize/preview` | render at most 5 seconds and return preview_url |
| GET | `/api/normalize/preview/{uuid}` | authenticated MP4 stream |
| POST | `/api/normalize/run` | claim upload and queue normalize job |

## Dashboard, templates and tokens

- `GET /api/dashboard/stats`, `/recent`
- `GET /api/autosu/templates`, `/runtime`, `/settings`
- `PUT /api/autosu/settings` is admin-only
- `GET/POST/DELETE /api/me/tokens`; plaintext personal token appears once at creation
- gallery/webhook/realtime routes are fail-closed in production

## Error and evidence contract

Expected JSON errors use stable `detail` codes and must not include exception text or absolute paths.
Every testcase stores redacted request/response/timing and screenshot files under a shared
`pair_id`. Consistency verifies echoed request ID plus normalized mode/text hashes.
