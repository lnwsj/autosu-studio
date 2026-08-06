"""
AutoSu Studio — Security helpers.

- Password hashing: bcrypt (via passlib)
- JWT access tokens: HS256, short-lived (15 min default)
- Refresh tokens: random 32 bytes, sha256-hashed at rest
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any

import bcrypt
import jwt

from .config import settings


# ---------------------------------------------------------------------------
# Password hashing (bcrypt direct — passlib is unmaintained and breaks on
# bcrypt >= 4.x; bcrypt is a thin stable API).
# ---------------------------------------------------------------------------
def _bcrypt_truncate(plain: str) -> bytes:
    """bcrypt only looks at the first 72 bytes; truncate safely."""
    return plain.encode("utf-8")[:72]


def hash_password(plain: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.bcrypt_rounds)
    digest = bcrypt.hashpw(_bcrypt_truncate(plain), salt)
    return digest.decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_bcrypt_truncate(plain), hashed.encode("ascii"))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Access token (JWT)
# ---------------------------------------------------------------------------
def _b64url_encode(raw: bytes) -> str:
    return secrets.base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padded = text + "=" * ((4 - len(text) % 4) % 4)
    return secrets.base64.urlsafe_b64decode(padded.encode("ascii"))


def create_access_token(*, user_id: int, email: str, role: str) -> tuple[str, int]:
    """Create a short-lived JWT access token.

    Returns (token, expires_at_unix).
    """
    now = int(time.time())
    exp = now + settings.auth_access_ttl_sec
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": exp,
    }
    token = jwt.encode(payload, settings.auth_secret, algorithm="HS256")
    return token, exp


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and verify a JWT access token. Returns payload or None."""
    try:
        # Reject non-canonical base64url spellings before signature validation.
        # Different final characters can otherwise decode to the same bytes when
        # they only alter unused padding bits, which makes tampering ambiguous in
        # logs and evidence even though the HMAC bytes are unchanged.
        parts = token.split(".")
        if len(parts) != 3 or any(_b64url_encode(_b64url_decode(part)) != part for part in parts):
            return None
        payload = jwt.decode(token, settings.auth_secret, algorithms=["HS256"])
    except (ValueError, UnicodeError):
        return None
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
    if payload.get("type") != "access":
        return None
    return payload


# ---------------------------------------------------------------------------
# Refresh token (random 32 bytes, hashed at rest)
# ---------------------------------------------------------------------------
def generate_refresh_token() -> tuple[str, str]:
    """Create a refresh token.

    Returns (raw_token, sha256_hash).
    The raw token is given to the user exactly once.
    """
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, digest


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def safe_compare(a: str, b: str) -> bool:
    """Constant-time string compare."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# ---------------------------------------------------------------------------
# API tokens (Bearer for programmatic access)
# ---------------------------------------------------------------------------
def generate_api_token() -> tuple[str, str, str]:
    """Create an API token.

    Returns (raw_token, sha256_hash, prefix).
    Format: `autosu_<43 base64url chars>` (47 total)
    """
    raw_bytes = secrets.token_bytes(32)
    raw = f"autosu_{_b64url_encode(raw_bytes)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    prefix = raw[:10]  # "autosu_xxx"
    return raw, digest, prefix


__all__ = [
    "hash_password",
    "verify_password",
    "create_access_token",
    "decode_access_token",
    "generate_refresh_token",
    "hash_refresh_token",
    "safe_compare",
    "generate_api_token",
]
