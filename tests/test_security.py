"""Security primitives tests — bcrypt + JWT + refresh/api tokens.

These are pure-function tests so we don't need a DB. Run with:
    pytest tests/test_security.py -v
or:
    python tests/test_security.py
"""
from __future__ import annotations

import time

from app.security import (
    create_access_token,
    decode_access_token,
    generate_api_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    safe_compare,
    verify_password,
)


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------
def test_password_roundtrip():
    plain = "correct horse battery staple"
    hashed = hash_password(plain)
    assert hashed != plain
    assert hashed.startswith("$2")  # bcrypt marker
    assert verify_password(plain, hashed) is True


def test_password_wrong():
    hashed = hash_password("secret123")
    assert verify_password("secret124", hashed) is False


def test_password_truncation_at_72_bytes():
    """bcrypt silently truncates past 72 bytes — make sure we don't reject valid short passwords."""
    plain = "x" * 80
    hashed = hash_password(plain)
    # The first 72 chars are what gets hashed; verify_password should still work
    assert verify_password(plain, hashed) is True


def test_password_garbage_hash_returns_false():
    assert verify_password("anything", "not-a-real-hash") is False


# ---------------------------------------------------------------------------
# JWT access tokens
# ---------------------------------------------------------------------------
def test_access_token_roundtrip():
    token, exp = create_access_token(user_id=42, email="a@b.c", role="user")
    assert token and isinstance(token, str)
    assert exp > int(time.time())
    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "42"
    assert payload["email"] == "a@b.c"
    assert payload["role"] == "user"
    assert payload["type"] == "access"


def test_access_token_invalid_returns_none():
    assert decode_access_token("not.a.real.jwt") is None
    assert decode_access_token("") is None


def test_access_token_wrong_secret_fails():
    token, _ = create_access_token(user_id=1, email="x@y.z", role="user")
    # Tamper with the signature by changing the last char
    tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
    assert decode_access_token(tampered) is None


# ---------------------------------------------------------------------------
# Refresh tokens (random + SHA-256)
# ---------------------------------------------------------------------------
def test_refresh_token_format():
    raw, digest = generate_refresh_token()
    assert len(raw) >= 32
    assert len(digest) == 64  # SHA-256 hex
    assert hash_refresh_token(raw) == digest


def test_refresh_token_unique():
    raws = {generate_refresh_token()[0] for _ in range(50)}
    assert len(raws) == 50  # extremely unlikely to collide


# ---------------------------------------------------------------------------
# API tokens (PAT)
# ---------------------------------------------------------------------------
def test_api_token_format():
    raw, digest, prefix = generate_api_token()
    # security.py uses the longer "autosu_" prefix (the routers use "asu_"
    # via secrets.token_urlsafe for new tokens; both formats coexist)
    assert raw.startswith("autosu_")
    assert len(raw) >= 47
    assert len(digest) == 64
    # prefix is first 10 chars including "autosu_"
    assert prefix == raw[:10]
    assert raw.startswith(prefix)


def test_safe_compare_basic():
    assert safe_compare("hello", "hello") is True
    assert safe_compare("hello", "world") is False
    assert safe_compare("", "") is True
    assert safe_compare("a", "") is False


if __name__ == "__main__":
    # Allow running without pytest for quick smoke checks
    import sys
    failures = 0
    tests = [
        test_password_roundtrip, test_password_wrong, test_password_truncation_at_72_bytes,
        test_password_garbage_hash_returns_false,
        test_access_token_roundtrip, test_access_token_invalid_returns_none,
        test_access_token_wrong_secret_fails,
        test_refresh_token_format, test_refresh_token_unique,
        test_api_token_format, test_safe_compare_basic,
    ]
    for t in tests:
        try:
            t()
            print(f"  ok  {t.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"  FAIL {t.__name__}: {e}")
            sys.exit(1)
        except Exception as e:
            failures += 1
            print(f"  ERR  {t.__name__}: {e}")
            sys.exit(1)
    print(f"\n{len(tests)} passed, {failures} failed")