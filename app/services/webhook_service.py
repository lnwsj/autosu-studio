"""Webhook service — outbound event delivery with HMAC signing + retry.

Triggered from job_service on state transitions (created, started, done,
error, cancelled). Each delivery is signed with the webhook's secret so
receivers can verify authenticity.

Design:
- Triggering is fire-and-forget: `trigger(event_type, payload)` returns
  immediately; actual HTTP POST runs in a background thread.
- Retry policy: 3 attempts with exponential backoff (1s, 2s, 4s) on
  network errors or 5xx responses. 4xx is treated as a permanent failure
  (no retry — fix your endpoint).
- Per-webhook event filter: comma-separated list, '*' = all events.
- Storage: every attempt is recorded in webhook_deliveries for debugging
  and audit. The last 100 deliveries are kept (oldest are pruned).

This is intentionally Redis-free — fine for single-worker. For multi-worker,
swap the in-process dict for Redis pub/sub or a queue.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from ..db import _utc_now, get_connection, transaction


logger = logging.getLogger("autosu.webhooks")

# Public constants for callers / docs.
EVENT_TYPES: tuple[str, ...] = (
    "job.created",
    "job.started",
    "job.done",
    "job.error",
    "job.cancelled",
)
ALL_EVENTS = "*"
DEFAULT_TIMEOUT_SEC = float(os.getenv("APP_WEBHOOK_TIMEOUT_SEC", "10") or 10)
DEFAULT_MAX_RETRIES = int(os.getenv("APP_WEBHOOK_MAX_RETRIES", "3") or 3)
DEFAULT_BACKOFF_BASE = float(os.getenv("APP_WEBHOOK_BACKOFF_BASE_SEC", "1.0") or 1.0)
DEFAULT_KEEP_DELIVERIES = int(os.getenv("APP_WEBHOOK_KEEP_DELIVERIES", "100") or 100)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_webhook_secret() -> str:
    """Generate a per-webhook signing secret (32 url-safe bytes → 43 chars)."""
    return f"whsec_{secrets.token_urlsafe(32)}"


def sign_payload(secret: str, body: bytes) -> str:
    """Compute HMAC-SHA256 signature, return 'sha256=<hex>'."""
    mac = hmac.new(secret.encode("utf-8"), body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def verify_signature(secret: str, body: bytes, signature: str) -> bool:
    """Constant-time compare of incoming signature."""
    expected = sign_payload(secret, body)
    return hmac.compare_digest(expected, str(signature or ""))


def _parse_events_field(events: str | list[str] | None) -> list[str]:
    """Normalize the stored events field into a list of event names.

    '*' (string or single-element list) → ['*'] (means "subscribe to all").
    Otherwise → comma-separated split + trimmed.
    """
    if events is None:
        return ["*"]
    if isinstance(events, list):
        if events == ["*"] or events == []:
            return ["*"]
        return [str(e).strip() for e in events if str(e).strip()]
    raw = str(events or "").strip()
    if not raw or raw == "*":
        return ["*"]
    return [e.strip() for e in raw.split(",") if e.strip()]


def _row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    # sqlite3.Row
    try:
        return {key: row[key] for key in row.keys()}
    except Exception:
        return {}


def _row_to_webhook_out(d: dict[str, Any]) -> dict[str, Any]:
    """Normalize a webhook row into a JSON-safe dict."""
    return {
        "id": int(d.get("id", 0) or 0),
        "url": str(d.get("url", "")),
        "events": _parse_events_field(d.get("events", "*")),
        "active": bool(int(d.get("active", 0) or 0)),
        "description": str(d.get("description", "") or ""),
        "created_at": str(d.get("created_at", "") or ""),
        "last_triggered_at": str(d.get("last_triggered_at", "") or ""),
        "last_status": int(d.get("last_status", 0) or 0),
    }


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------
def list_webhooks(user_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, url, events, active, description, created_at, "
        "last_triggered_at, last_status FROM webhooks "
        "WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    return [_row_to_webhook_out(_row_to_dict(r)) for r in rows]


def get_webhook(webhook_id: int, *, user_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT id, user_id, url, events, active, description, created_at, "
        "last_triggered_at, last_status FROM webhooks "
        "WHERE id = ? AND user_id = ?",
        (webhook_id, user_id),
    ).fetchone()
    if not row:
        return None
    return _row_to_webhook_out(_row_to_dict(row))


def create_webhook(
    *,
    user_id: int,
    url: str,
    events: list[str] | str,
    description: str = "",
) -> dict[str, Any]:
    """Create a webhook. Returns the dict including the plaintext secret.

    The secret is shown to the caller exactly once at creation time and
    is never returned by any other endpoint.
    """
    secret = generate_webhook_secret()
    events_field = "*" if events == "*" or events == ["*"] else ",".join(events)
    now = _now_iso()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO webhooks (user_id, url, secret, events, active, "
            "description, created_at, last_triggered_at, last_status) "
            "VALUES (?, ?, ?, ?, 1, ?, ?, '', 0)",
            (user_id, str(url), secret, events_field, description, now),
        )
        webhook_id = int(cur.lastrowid)
    d = get_webhook(webhook_id, user_id=user_id) or {}
    d["secret"] = secret
    return d


def update_webhook(
    webhook_id: int,
    *,
    user_id: int,
    url: str | None = None,
    events: list[str] | str | None = None,
    active: bool | None = None,
    description: str | None = None,
) -> dict[str, Any] | None:
    sets: list[str] = []
    args: list[Any] = []
    if url is not None:
        sets.append("url = ?")
        args.append(str(url))
    if events is not None:
        events_field = "*" if events == "*" or events == ["*"] else ",".join(events)
        sets.append("events = ?")
        args.append(events_field)
    if active is not None:
        sets.append("active = ?")
        args.append(1 if active else 0)
    if description is not None:
        sets.append("description = ?")
        args.append(str(description))
    if not sets:
        return get_webhook(webhook_id, user_id=user_id)
    args.extend([webhook_id, user_id])
    with transaction() as conn:
        conn.execute(
            f"UPDATE webhooks SET {', '.join(sets)} WHERE id = ? AND user_id = ?",
            tuple(args),
        )
    return get_webhook(webhook_id, user_id=user_id)


def delete_webhook(webhook_id: int, *, user_id: int) -> bool:
    with transaction() as conn:
        cur = conn.execute(
            "DELETE FROM webhooks WHERE id = ? AND user_id = ?",
            (webhook_id, user_id),
        )
        return bool(cur.rowcount and cur.rowcount > 0)


def list_deliveries(
    webhook_id: int,
    *,
    user_id: int,
    limit: int = 50,
) -> list[dict[str, Any]]:
    conn = get_connection()
    # Ownership check
    own = conn.execute(
        "SELECT id FROM webhooks WHERE id = ? AND user_id = ?",
        (webhook_id, user_id),
    ).fetchone()
    if not own:
        return []
    rows = conn.execute(
        "SELECT id, event_type, job_id, status_code, attempt, error, "
        "delivered_at, created_at "
        "FROM webhook_deliveries WHERE webhook_id = ? "
        "ORDER BY id DESC LIMIT ?",
        (webhook_id, max(1, min(200, int(limit)))),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = _row_to_dict(r)
        out.append({
            "id": int(d.get("id", 0) or 0),
            "event_type": str(d.get("event_type", "")),
            "job_id": str(d.get("job_id", "") or ""),
            "status_code": int(d.get("status_code", 0) or 0),
            "attempt": int(d.get("attempt", 0) or 0),
            "error": str(d.get("error", "") or ""),
            "delivered_at": str(d.get("delivered_at", "") or ""),
            "created_at": str(d.get("created_at", "") or ""),
        })
    return out


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------
def trigger(event_type: str, job: dict[str, Any]) -> int:
    """Fire-and-forget dispatch of an event to all matching webhooks.

    Looks up active webhooks for the job's owner, filters by event_type,
    and spawns a background thread per webhook to POST the payload.
    Returns the number of webhooks that were scheduled.
    """
    from ..config import settings

    if not settings.webhooks_enabled:
        return 0
    if event_type not in EVENT_TYPES:
        logger.warning("[webhook] unknown event_type=%s — skipping", event_type)
        return 0
    user_id = int(job.get("user_id") or 0)
    if not user_id:
        return 0
    try:
        conn = get_connection()
        rows = conn.execute(
            "SELECT id, url, secret, events FROM webhooks "
            "WHERE user_id = ? AND active = 1",
            (user_id,),
        ).fetchall()
    except Exception as exc:
        logger.warning("[webhook] failed to fetch webhooks for user_id=%s: %s", user_id, exc)
        return 0
    payload = _build_payload(event_type, job)
    scheduled = 0
    for r in rows:
        d = _row_to_dict(r)
        events = _parse_events_field(d.get("events", "*"))
        if events != ["*"] and event_type not in events:
            continue
        webhook_id = int(d.get("id", 0) or 0)
        # Background thread — never block the caller.
        try:
            t = threading.Thread(
                target=_deliver_with_retry,
                args=(webhook_id, str(d.get("url", "")), str(d.get("secret", "")),
                      event_type, str(job.get("id", "")), payload),
                daemon=True,
                name=f"webhook-deliver-{webhook_id}",
            )
            t.start()
            scheduled += 1
        except Exception as exc:
            logger.exception("[webhook] failed to spawn delivery thread: %s", exc)
    if scheduled:
        logger.info("[webhook] scheduled %d delivery(ies) for event=%s job=%s",
                    scheduled, event_type, job.get("id", ""))
    return scheduled


def _build_payload(event_type: str, job: dict[str, Any]) -> dict[str, Any]:
    """Build the JSON payload sent to subscribers."""
    return {
        "event": event_type,
        "delivered_at": _now_iso(),
        "job": {
            "id": str(job.get("id", "")),
            "user_id": int(job.get("user_id", 0) or 0),
            "mode": str(job.get("mode", "autosu_only")),
            "status": str(job.get("status", "")),
            "input_filename": str(job.get("input_filename", "")),
            "input_size": int(job.get("input_size", 0) or 0),
            "progress_pct": int(job.get("progress_pct", 0) or 0),
            "error": str(job.get("error", "") or ""),
            "output_paths": [Path(str(value)).name for value in (job.get("output_paths") or [])],
            "total_outputs": int(job.get("total_outputs", 0) or 0),
            "total_output_bytes": int(job.get("total_output_bytes", 0) or 0),
            "created_at": str(job.get("created_at", "") or ""),
            "finished_at": str(job.get("finished_at", "") or ""),
        },
    }


def _record_delivery(
    *,
    webhook_id: int,
    job_id: str,
    event_type: str,
    payload: dict[str, Any],
    status_code: int,
    response_body: str,
    attempt: int,
    error: str,
) -> None:
    """Persist one delivery attempt (best-effort, never raises)."""
    try:
        now = _now_iso()
        with transaction() as conn:
            conn.execute(
                "INSERT INTO webhook_deliveries "
                "(webhook_id, job_id, event_type, payload, status_code, "
                "response_body, attempt, error, delivered_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (webhook_id, job_id, event_type, json.dumps(payload, ensure_ascii=False),
                 int(status_code), response_body[:2000], int(attempt), error[:500],
                 now if status_code > 0 else "", now),
            )
            # Prune oldest entries beyond the keep limit (cheap, single webhooks row)
            keep = DEFAULT_KEEP_DELIVERIES
            conn.execute(
                "DELETE FROM webhook_deliveries WHERE webhook_id = ? AND id <= "
                "(SELECT id FROM webhook_deliveries WHERE webhook_id = ? "
                "ORDER BY id DESC LIMIT 1 OFFSET ?)",
                (webhook_id, webhook_id, keep),
            )
            conn.execute(
                "UPDATE webhooks SET last_triggered_at = ?, last_status = ? "
                "WHERE id = ?",
                (now, int(status_code), webhook_id),
            )
    except Exception as exc:
        logger.warning("[webhook] failed to record delivery for wh=%s: %s", webhook_id, exc)


def _deliver_with_retry(
    webhook_id: int,
    url: str,
    secret: str,
    event_type: str,
    job_id: str,
    payload: dict[str, Any],
) -> None:
    """POST the payload with HMAC signing. Retries with exponential backoff."""
    if not url:
        _record_delivery(
            webhook_id=webhook_id, job_id=job_id, event_type=event_type,
            payload=payload, status_code=0, response_body="",
            attempt=0, error="empty url",
        )
        return
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    signature = sign_payload(secret, body)
    delivery_id = uuid.uuid4().hex
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "AutoSu-Webhooks/1.0",
        "X-AutoSu-Event": event_type,
        "X-AutoSu-Delivery": delivery_id,
        "X-AutoSu-Signature": signature,
        "X-AutoSu-Timestamp": str(int(time.time())),
    }

    last_status = 0
    last_body = ""
    last_error = ""
    for attempt in range(1, max(1, DEFAULT_MAX_RETRIES) + 1):
        try:
            req = urlrequest.Request(
                url, data=body, method="POST", headers=headers,
            )
            with urlrequest.urlopen(req, timeout=DEFAULT_TIMEOUT_SEC) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                status = int(getattr(resp, "status", 200))
            last_status = status
            last_body = raw[:500]
            last_error = ""
            if 200 <= status < 300:
                # Success
                _record_delivery(
                    webhook_id=webhook_id, job_id=job_id, event_type=event_type,
                    payload=payload, status_code=status, response_body=last_body,
                    attempt=attempt, error="",
                )
                logger.info(
                    "[webhook] delivered wh=%s event=%s status=%d attempt=%d",
                    webhook_id, event_type, status, attempt,
                )
                return
            if 400 <= status < 500 and status != 408 and status != 429:
                # Permanent client error — don't retry
                _record_delivery(
                    webhook_id=webhook_id, job_id=job_id, event_type=event_type,
                    payload=payload, status_code=status, response_body=last_body,
                    attempt=attempt, error=f"http {status}",
                )
                logger.warning(
                    "[webhook] permanent failure wh=%s status=%d (no retry)",
                    webhook_id, status,
                )
                return
            last_error = f"http {status}"
        except urlerror.HTTPError as exc:
            last_status = int(getattr(exc, "code", 0))
            try:
                last_body = exc.read().decode("utf-8", errors="ignore")[:500]
            except Exception:
                last_body = ""
            last_error = f"http {last_status}"
            if 400 <= last_status < 500 and last_status not in (408, 429):
                _record_delivery(
                    webhook_id=webhook_id, job_id=job_id, event_type=event_type,
                    payload=payload, status_code=last_status, response_body=last_body,
                    attempt=attempt, error=last_error,
                )
                logger.warning("[webhook] permanent failure wh=%s status=%d",
                               webhook_id, last_status)
                return
        except (urlerror.URLError, TimeoutError, OSError) as exc:
            last_status = 0
            last_body = ""
            last_error = f"network: {exc}"[:500]
            logger.info("[webhook] transient error wh=%s attempt=%d: %s",
                        webhook_id, attempt, last_error)
        except Exception as exc:
            last_status = 0
            last_body = ""
            last_error = f"unexpected: {exc}"[:500]
            logger.exception("[webhook] unexpected error wh=%s: %s", webhook_id, exc)

        # Record this attempt and back off before next try
        _record_delivery(
            webhook_id=webhook_id, job_id=job_id, event_type=event_type,
            payload=payload, status_code=last_status, response_body=last_body,
            attempt=attempt, error=last_error,
        )
        if attempt < DEFAULT_MAX_RETRIES:
            delay = DEFAULT_BACKOFF_BASE * (2 ** (attempt - 1))
            time.sleep(min(delay, 30.0))

    logger.warning("[webhook] exhausted retries wh=%s event=%s last_status=%d",
                   webhook_id, event_type, last_status)


def dispatch_test(webhook_id: int, *, user_id: int) -> bool:
    """Send a synthetic 'ping' event to verify the endpoint works."""
    wh = get_webhook(webhook_id, user_id=user_id)
    if not wh:
        return False
    payload = {
        "event": "webhook.ping",
        "delivered_at": _now_iso(),
        "message": "This is a test delivery from AutoSu Studio.",
    }
    try:
        t = threading.Thread(
            target=_deliver_with_retry,
            args=(webhook_id, str(wh.get("url", "")), _get_secret_for_webhook(webhook_id),
                  "webhook.ping", "", payload),
            daemon=True,
            name=f"webhook-test-{webhook_id}",
        )
        t.start()
        return True
    except Exception as exc:
        logger.exception("[webhook] failed to spawn test delivery: %s", exc)
        return False


def _get_secret_for_webhook(webhook_id: int) -> str:
    """Look up the secret for a webhook (used by test delivery only)."""
    try:
        conn = get_connection()
        row = conn.execute(
            "SELECT secret FROM webhooks WHERE id = ?", (webhook_id,),
        ).fetchone()
        return str(row["secret"]) if row else ""
    except Exception:
        return ""


__all__ = [
    "EVENT_TYPES",
    "ALL_EVENTS",
    "generate_webhook_secret",
    "sign_payload",
    "verify_signature",
    "list_webhooks",
    "get_webhook",
    "create_webhook",
    "update_webhook",
    "delete_webhook",
    "list_deliveries",
    "trigger",
    "dispatch_test",
]
