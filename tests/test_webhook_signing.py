"""Webhook signing tests — HMAC + payload round-trip.

Pure-function tests, no DB needed. Run with:
    pytest tests/test_webhook_signing.py -v
"""
from __future__ import annotations

import json

from app.services.webhook_service import (
    sign_payload,
    verify_signature,
    generate_webhook_secret,
    _parse_events_field,
)


def test_secret_format():
    secret = generate_webhook_secret()
    assert secret.startswith("whsec_")
    assert len(secret) >= 40


def test_signature_roundtrip():
    secret = generate_webhook_secret()
    body = json.dumps({"event": "job.done", "job_id": "abc"}).encode("utf-8")
    sig = sign_payload(secret, body)
    assert sig.startswith("sha256=")
    assert verify_signature(secret, body, sig) is True


def test_signature_wrong_secret():
    secret_a = generate_webhook_secret()
    secret_b = generate_webhook_secret()
    body = b'{"hello": "world"}'
    sig = sign_payload(secret_a, body)
    assert verify_signature(secret_b, body, sig) is False


def test_signature_tampered_body():
    secret = generate_webhook_secret()
    body = b'{"amount": 100}'
    sig = sign_payload(secret, body)
    tampered = b'{"amount": 999}'
    assert verify_signature(secret, tampered, sig) is False


def test_signature_empty_signature_rejected():
    secret = generate_webhook_secret()
    body = b'{"x":1}'
    assert verify_signature(secret, body, "") is False


def test_parse_events_star_string():
    assert _parse_events_field("*") == ["*"]


def test_parse_events_empty_string_defaults_to_star():
    assert _parse_events_field("") == ["*"]
    assert _parse_events_field(None) == ["*"]


def test_parse_events_list_star():
    assert _parse_events_field(["*"]) == ["*"]
    assert _parse_events_field([]) == ["*"]


def test_parse_events_csv_string():
    assert _parse_events_field("job.done,job.error") == ["job.done", "job.error"]


def test_parse_events_list():
    assert _parse_events_field(["job.done", "job.error"]) == ["job.done", "job.error"]


def test_parse_events_trims_whitespace():
    assert _parse_events_field(" job.done , job.error ") == ["job.done", "job.error"]


if __name__ == "__main__":
    import sys
    failures = 0
    tests = [
        test_secret_format,
        test_signature_roundtrip, test_signature_wrong_secret,
        test_signature_tampered_body, test_signature_empty_signature_rejected,
        test_parse_events_star_string, test_parse_events_empty_string_defaults_to_star,
        test_parse_events_list_star, test_parse_events_csv_string,
        test_parse_events_list, test_parse_events_trims_whitespace,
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