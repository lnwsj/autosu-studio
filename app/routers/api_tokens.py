"""API tokens router — /api/me/tokens

Allows users to create, list, and revoke personal access tokens (PAT) for
using the AutoSu API programmatically (curl, Python, JavaScript, etc.).
The token plaintext is returned ONCE at creation time, then only the
hash + prefix are stored.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_connection, transaction
from ..deps import get_current_user
from ..models.api_token import ApiTokenCreate, ApiTokenOut, ApiTokenCreated

router = APIRouter(prefix="/api/me/tokens", tags=["api-tokens"])


def _hash_token(token: str) -> str:
    """SHA-256 hex digest of the token plaintext (never stored as plaintext)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.get("", response_model=list[ApiTokenOut])
def list_tokens(user: dict = Depends(get_current_user)) -> list[ApiTokenOut]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, name, token_prefix, created_at, last_used_at "
        "FROM api_tokens WHERE user_id = ? ORDER BY id DESC",
        (int(user["id"]),),
    ).fetchall()
    out: list[ApiTokenOut] = []
    for r in rows:
        item = dict(r)
        out.append(ApiTokenOut(
            id=int(item["id"]),
            name=str(item.get("name", "")),
            token_prefix=str(item.get("token_prefix", "")),
            created_at=str(item.get("created_at", "")),
            last_used_at=str(item.get("last_used_at", "") or ""),
        ))
    return out


@router.post("", response_model=ApiTokenCreated, status_code=201)
def create_token(
    payload: ApiTokenCreate,
    user: dict = Depends(get_current_user),
) -> ApiTokenCreated:
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    if len(name) > 80:
        raise HTTPException(status_code=400, detail="name too long (max 80)")
    # Limit tokens per user (prevent abuse)
    conn = get_connection()
    cnt = conn.execute(
        "SELECT COUNT(*) AS c FROM api_tokens WHERE user_id = ?",
        (int(user["id"]),),
    ).fetchone()
    if int(cnt["c"]) >= 10:
        raise HTTPException(status_code=400, detail="max 10 tokens per user")
    # Generate: prefix_43urlsafe (47 total)
    raw = f"asu_{secrets.token_urlsafe(32)}"
    token_hash = _hash_token(raw)
    token_prefix = raw[:10]  # show e.g. "asu_aB3xY7..."
    now = datetime.now(timezone.utc).isoformat()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO api_tokens (user_id, name, token_hash, token_prefix, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (int(user["id"]), name, token_hash, token_prefix, now),
        )
        token_id = int(cur.lastrowid)
    return ApiTokenCreated(
        id=token_id,
        name=name,
        token_prefix=token_prefix,
        token=raw,  # plaintext, only returned ONCE
        created_at=now,
    )


@router.delete("/{token_id}", response_model=dict)
def revoke_token(token_id: int, user: dict = Depends(get_current_user)) -> dict:
    with transaction() as conn:
        cur = conn.execute(
            "DELETE FROM api_tokens WHERE id = ? AND user_id = ?",
            (int(token_id), int(user["id"])),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="token not found")
    return {"ok": True, "deleted_id": int(token_id)}


__all__ = ["router"]
