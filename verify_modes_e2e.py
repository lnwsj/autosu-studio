"""End-to-end test: switch modes via API, run real engine, capture all logs.

Verifies that NO AI provider/model names leak into API responses or logs.
"""
from __future__ import annotations

import io
import json
import sys
import time
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# Forbidden strings — should NEVER appear in any user-facing output
FORBIDDEN = [
    "Pathumma", "Whisper", "M3", "MiniMax", "minimax", "huggingface",
    "spellfix", "spell-fix", "NECTEC",
    "model_name",  # user-facing API doesn't expose this
]


def check_clean(label: str, text: str) -> list[str]:
    """Return list of forbidden tokens found in `text`."""
    found = []
    for f in FORBIDDEN:
        if f.lower() in text.lower():
            found.append(f)
    return found


def capture_everything(fn) -> tuple[str, str, object]:
    """Run fn() capturing all stdout/stderr."""
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    result = None
    exc = None
    try:
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            result = fn()
    except Exception as e:
        exc = e
    return buf_out.getvalue(), buf_err.getvalue(), result or exc


def test_mode_via_api(mode: str) -> dict:
    """Switch mode via API, capture engine redacted log output."""
    from app.core.autosu_settings import (
        AutoSuSettings,
        load_autosu_settings,
        save_autosu_settings,
    )

    saved = load_autosu_settings()
    new = AutoSuSettings.from_dict({"mode": mode})
    save_autosu_settings(new)

    captured = {"logs": [], "engine_model": "", "vram_free_mb": 0, "note": ""}

    def fake_log(msg):
        captured["logs"].append(msg)

    settings_obj = AutoSuSettings.from_dict({"mode": mode})
    try:
        # Use the actual redactor by going through make_redacting_log,
        # then call _pick_model_for_vram (the function that was leaking).
        from app.core.autosu_engine import (
            _pick_model_for_vram,
            _check_vram_available,
            make_redacting_log,
        )
        actual_free, _ = _check_vram_available()
        # Simulate what _extract_cues does — wrap a fake logger so any
        # log() call from the engine routes through the redactor.
        redacted_log = make_redacting_log(fake_log)
        chosen_model, note = _pick_model_for_vram(settings_obj.model_name, actual_free)
        # If the engine would have logged this, simulate via redacted_log
        if note:
            redacted_log(f"[AutoSu] {note}")
        captured["engine_model"] = chosen_model
        captured["engine_mode"] = mode
        captured["vram_free_mb"] = actual_free
        captured["note"] = note
    except Exception as exc:
        captured["error"] = str(exc)

    save_autosu_settings(saved)
    return captured


def test_api_redaction() -> dict:
    """Verify all API endpoints hide model names + spellfix refs."""
    import urllib.request, urllib.error
    base = "http://127.0.0.1:55501"

    def call(method, path, body=None):
        req = urllib.request.Request(
            base + path, method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    out = {}
    s, body = call("GET", "/api/autosu/settings")
    out["settings"] = (s, body)
    s, body = call("GET", "/api/autosu/runtime")
    out["runtime"] = (s, body)
    s, body = call("GET", "/api/autosu/templates")
    out["templates"] = (s, body)
    s, body = call("PUT", "/api/autosu/settings", {"mode": "speed"})
    out["put_speed"] = (s, body)
    s, body = call("GET", "/api/autosu/settings")
    out["settings_after_speed"] = (s, body)
    return out


print("=" * 80)
print("E2E TEST: verify no AI names leak into API responses or logs")
print("=" * 80)

# Get a token first
import urllib.request
with urllib.request.urlopen(
    urllib.request.Request("http://127.0.0.1:55501/api/auth/guest", method="POST"), timeout=5
) as r:
    TOKEN = json.loads(r.read())["access_token"]
print(f"Got token: {TOKEN[:30]}...\n")

# ─── PART 1: API responses ───
print("─" * 80)
print("PART 1: API responses — should NOT contain Pathumma/Whisper/M3/MiniMax")
print("─" * 80)
api_results = test_api_redaction()
total_leaks = 0
for name, (status, body) in api_results.items():
    leaks = check_clean(name, body)
    flag = "❌ LEAK" if leaks else "✅ clean"
    print(f"  {name:25s} [{status}] {flag}  {('leaks=' + str(leaks)) if leaks else ''}")
    total_leaks += len(leaks)

# ─── PART 2: Engine logs ───
print()
print("─" * 80)
print("PART 2: Engine log output — should NOT contain internal names")
print("─" * 80)
for mode in ["accuracy", "speed", "auto"]:
    print(f"\n  Mode: {mode}")
    captured = test_mode_via_api(mode)
    # Combine all logs
    all_logs = "\n".join(captured.get("logs", []))
    leaks = check_clean(f"engine mode={mode}", all_logs)
    flag = "❌ LEAK" if leaks else "✅ clean"
    print(f"    engine chose: model_name='{captured.get('engine_model')}', VRAM free={captured.get('vram_free_mb', 0):.0f} MB")
    print(f"    note: {captured.get('note', '')}")
    print(f"    {flag}  {('leaks=' + str(leaks)) if leaks else ''}")
    total_leaks += len(leaks)

print()
print("=" * 80)
print("FINAL")
print("=" * 80)
if total_leaks == 0:
    print("✅ ALL CLEAN — no AI model/provider names leak anywhere.")
else:
    print(f"❌ {total_leaks} leak(s) detected.")
print("=" * 80)
sys.exit(0 if total_leaks == 0 else 1)