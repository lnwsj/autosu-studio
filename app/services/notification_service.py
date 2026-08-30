"""Persistent, user-scoped notifications."""
from __future__ import annotations

from typing import Any

from ..db import _utc_now, get_connection, transaction


def _row_to_notification(row: Any) -> dict:
    def _value(key: str, default: Any = "") -> Any:
        try:
            value = row[key]
        except (KeyError, IndexError):
            return default
        return default if value is None else value

    return {
        "id": int(_value("id", 0)),
        "job_id": str(_value("job_id", "")),
        "kind": str(_value("kind", "info")),
        "title": str(_value("title", "")),
        "message": str(_value("message", "")),
        "created_at": str(_value("created_at", "")),
        "read_at": str(_value("read_at", "")),
    }


def create_notification(
    *,
    user_id: int,
    kind: str,
    title: str,
    message: str,
    job_id: str = "",
) -> dict:
    """Create a notification, deduplicating terminal job notifications.

    A worker retry or duplicate terminal callback must not produce a second
    unread item for the same user/job/kind.
    """
    user_id = int(user_id)
    kind = str(kind or "info")[:32]
    title = str(title or "Notification")[:255]
    message = str(message or "")[:2000]
    job_id = str(job_id or "")[:64]
    with transaction() as conn:
        if job_id:
            existing = conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? AND job_id = ? "
                "AND kind = ? ORDER BY id DESC LIMIT 1",
                (user_id, job_id, kind),
            ).fetchone()
            if existing:
                return _row_to_notification(existing)
        now = _utc_now()
        cur = conn.execute(
            "INSERT INTO notifications (user_id, job_id, kind, title, message, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, job_id, kind, title, message, now),
        )
        notification_id = int(cur.lastrowid)
    row = get_notification(notification_id, user_id=user_id)
    if not row:
        raise RuntimeError("notification disappeared after insert")
    return row


def get_notification(notification_id: int, *, user_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT id, job_id, kind, title, message, created_at, read_at "
        "FROM notifications WHERE id = ? AND user_id = ?",
        (int(notification_id), int(user_id)),
    ).fetchone()
    return _row_to_notification(row) if row else None


def list_notifications(
    *, user_id: int, limit: int = 50, unread_only: bool = False
) -> tuple[list[dict], int]:
    limit = max(1, min(100, int(limit)))
    conn = get_connection()
    where = ["user_id = ?"]
    args: list[Any] = [int(user_id)]
    if unread_only:
        where.append("read_at = ''")
    rows = conn.execute(
        "SELECT id, job_id, kind, title, message, created_at, read_at "
        f"FROM notifications WHERE {' AND '.join(where)} "
        "ORDER BY id DESC LIMIT ?",
        (*args, limit),
    ).fetchall()
    unread = conn.execute(
        "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND read_at = ''",
        (int(user_id),),
    ).fetchone()
    unread_count = int(unread["c"]) if unread else 0
    return [_row_to_notification(row) for row in rows], unread_count


def mark_read(notification_id: int, *, user_id: int) -> bool:
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ? "
            "AND read_at = ''",
            (_utc_now(), int(notification_id), int(user_id)),
        )
    return bool(cur.rowcount)


def mark_all_read(*, user_id: int) -> int:
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at = ''",
            (_utc_now(), int(user_id)),
        )
    return int(cur.rowcount or 0)


__all__ = [
    "create_notification",
    "get_notification",
    "list_notifications",
    "mark_read",
    "mark_all_read",
]
