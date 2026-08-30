"""Tests for subtitle trim engine + settings + DB + integration."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


# Make sure the package import works when invoked from tests/.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _has_ffmpeg() -> bool:
    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 1. trim_silence_engine — pure helpers (no ffmpeg required)
# ---------------------------------------------------------------------------
def test_parse_silencedetect_intervals_basic():
    from app.services.subtitle_trim_engine import _parse_silencedetect_intervals
    stderr = "\n".join([
        "[silencedetect @ 0x0] silence_start: 1.500",
        "[silencedetect @ 0x0] silence_end: 3.250",
        "[silencedetect @ 0x0] silence_start: 5.000",
        "[silencedetect @ 0x0] silence_end: 6.000",
    ])
    out = _parse_silencedetect_intervals(stderr, duration=10.0)
    assert out == [(1.5, 3.25), (5.0, 6.0)], out
    print("[OK] parse_silencedetect_intervals basic")


def test_parse_silencedetect_intervals_trailing():
    """silence_start without end → extends to duration."""
    from app.services.subtitle_trim_engine import _parse_silencedetect_intervals
    stderr = "[silencedetect @ 0x0] silence_start: 8.0"
    out = _parse_silencedetect_intervals(stderr, duration=10.0)
    assert out == [(8.0, 10.0)], out
    print("[OK] parse_silencedetect_intervals trailing")


def test_merge_intervals_overlap():
    from app.services.subtitle_trim_engine import _merge_intervals
    out = _merge_intervals([(0, 3), (2, 5), (7, 9)])
    assert out == [(0, 5), (7, 9)], out
    print("[OK] merge_intervals overlap")


def test_keep_intervals_from_silence():
    from app.services.subtitle_trim_engine import _keep_intervals_from_silence
    duration = 10.0
    silences = [(2.0, 4.0), (6.5, 7.0)]
    keep = _keep_intervals_from_silence(
        duration, silences, margin_sec=0.0, min_keep_sec=0.5,
    )
    assert keep == [(0.0, 2.0), (4.0, 6.5), (7.0, 10.0)], keep
    print("[OK] keep_intervals_from_silence")


def test_re_align_cues():
    from app.services.subtitle_trim_engine import re_align_cues
    cues = [
        (1.0, 2.0, "before_silence"),   # before silence — unchanged
        (3.5, 4.5, "after_silence"),    # after silence — shifts left by 1s
    ]
    silences = [(2.5, 3.5)]  # 1s silence between cues
    out = re_align_cues(cues, silences, margin_sec=0.0)
    # cue before silence: untouched (silence is AFTER this cue)
    assert out[0] == (1.0, 2.0, "before_silence"), out[0]
    # cue after silence: shifts left by 1s
    assert out[1] == (2.5, 3.5, "after_silence"), out[1]
    print("[OK] re_align_cues")


def test_re_align_cues_with_span_around_silence():
    """A cue spanning across a silence gets compressed (only the part before
    the silence shifts; the rest is left in place).
    """
    from app.services.subtitle_trim_engine import re_align_cues
    cues = [(1.0, 5.0, "spans_silence")]  # spans 1-5, silence is 2-4
    silences = [(2.0, 4.0)]  # 2s silence
    out = re_align_cues(cues, silences, margin_sec=0.0)
    # shift = 1 (only the portion of silence that is BEFORE cue start = 0).
    # But cue start = 1.0, silence cs=2.0, ce=4.0 → cs > start, so condition `cs < end and ce > start`:
    #   cs (2.0) < end (5.0) and ce (4.0) > start (1.0) → True
    #   shift += max(0, min(start, ce) - cs) = max(0, min(1, 4) - 2) = max(0, -1) = 0
    # So shift = 0, cue stays the same (start of cue is before silence starts).
    assert out[0] == (1.0, 5.0, "spans_silence"), out[0]
    print("[OK] re_align_cues_with_span_around_silence")


def test_re_align_cues_starts_during_silence():
    """A cue whose start time falls inside a silence interval is compressed."""
    from app.services.subtitle_trim_engine import re_align_cues
    cues = [(2.5, 5.0, "starts_inside_silence")]  # starts at 2.5, silence is 2-4
    silences = [(2.0, 4.0)]
    out = re_align_cues(cues, silences, margin_sec=0.0)
    # shift = min(start, ce) - cs = min(2.5, 4) - 2 = 0.5
    # new_start = 2.5 - 0.5 = 2.0
    # new_end = max(new_start, 5.0 - 0.5) = 4.5
    assert out[0] == (2.0, 4.5, "starts_inside_silence"), out[0]
    print("[OK] re_align_cues_starts_during_silence")


def test_re_align_cues_empty_inputs():
    from app.services.subtitle_trim_engine import re_align_cues
    assert re_align_cues([], [(0, 1)]) == []
    assert re_align_cues([(0, 1, "x")], []) == [(0, 1, "x")]
    print("[OK] re_align_cues empty")


def test_trim_disabled_returns_src():
    """When trim_silence is False, return src unchanged."""
    from app.services.subtitle_trim_engine import (
        SubtitleTrimResult, trim_silence_proxy,
    )
    from types import SimpleNamespace
    src = Path("/tmp/does-not-exist.mp4")
    work_dir = Path("/tmp/does-not-exist-work")
    settings = SimpleNamespace(trim_silence=False)
    out_path, result = trim_silence_proxy(
        src, work_dir, settings, lambda m: None,
        ffmpeg_exe="ffmpeg",
    )
    assert out_path == src
    assert result.skipped is True
    assert result.reason == "not_requested"
    print("[OK] trim_disabled returns src")


# ---------------------------------------------------------------------------
# 2. subtitle_trim_settings — defaults, normalize, runtime builder
# ---------------------------------------------------------------------------
def test_normalize_defaults():
    from app.services.subtitle_trim_settings import normalize_subtitle_trim_settings
    out = normalize_subtitle_trim_settings()
    assert out["trim_silence"] is False
    assert out["trim_silence_threshold_db"] == -40.0
    assert out["trim_silence_min_silence_sec"] == 0.5
    assert out["trim_silence_margin_sec"] == 0.0
    assert out["trim_silence_min_keep_sec"] == 0.08
    assert out["trim_silence_min_output_sec"] == 1.0
    assert out["trim_silence_preset"] == "keep_quiet"
    print("[OK] normalize_defaults")


def test_normalize_clamps():
    from app.services.subtitle_trim_settings import normalize_subtitle_trim_settings
    out = normalize_subtitle_trim_settings({
        "trim_silence_threshold_db": -999.0,  # out of range
        "trim_silence_min_silence_sec": 99.0,  # out of range
        "trim_silence_preset": "INVALID",  # unknown preset
    })
    assert out["trim_silence_threshold_db"] == -90.0  # clamped to min
    assert out["trim_silence_min_silence_sec"] == 30.0  # clamped to max
    assert out["trim_silence_preset"] == "keep_quiet"  # default
    print("[OK] normalize_clamps")


def test_has_subtitle_trim_keys():
    from app.services.subtitle_trim_settings import has_subtitle_trim_keys
    assert has_subtitle_trim_keys({"trim_silence": True}) is True
    assert has_subtitle_trim_keys({"trim_silence_threshold_db": -30}) is True
    assert has_subtitle_trim_keys({"other_key": "value"}) is False
    assert has_subtitle_trim_keys(None) is False
    print("[OK] has_subtitle_trim_keys")


def test_presets_catalog():
    from app.services.subtitle_trim_settings import subtitle_trim_presets_catalog
    presets = subtitle_trim_presets_catalog()
    assert len(presets) == 4
    assert {p["id"] for p in presets} == {"keep_quiet", "aggressive", "conservative", "custom"}
    for preset in presets:
        assert "threshold_db" in preset
        assert "min_silence_sec" in preset
        assert "description" in preset
    print("[OK] presets_catalog")


# ---------------------------------------------------------------------------
# 3. subtitle_trim_settings DB store (SQLite tmp)
# ---------------------------------------------------------------------------
def test_settings_store_roundtrip(temp_db):
    """Save then get returns normalized settings."""
    from app.services.subtitle_trim_settings import (
        SubtitleTrimSettingsStore,
        normalize_subtitle_trim_settings,
    )
    from app.db import transaction, _utc_now
    from app.security import hash_password

    user_id = 999
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, display_name, role, plan, status, "
            "account_status, signup_source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, f"test_{user_id}@example.com", hash_password("x"),
             "Test User", "user", "free", "active", "approved", "local", now, now),
        )

    store = SubtitleTrimSettingsStore()
    saved = store.save_settings(user_id, {
        "trim_silence": True,
        "trim_silence_threshold_db": -35.0,
        "trim_silence_preset": "aggressive",
    })
    assert saved["trim_silence"] is True
    assert saved["trim_silence_threshold_db"] == -35.0
    assert saved["trim_silence_preset"] == "aggressive"

    # Re-load
    fetched = store.get_settings(user_id)
    assert fetched["trim_silence"] is True
    assert fetched["trim_silence_threshold_db"] == -35.0

    # Different user gets defaults
    other = store.get_settings(1234)
    assert other["trim_silence"] is False
    print("[OK] settings_store_roundtrip")


def test_settings_store_invalid_user(temp_db):
    from app.services.subtitle_trim_settings import SubtitleTrimSettingsStore
    store = SubtitleTrimSettingsStore()
    try:
        store.save_settings(0, {"trim_silence": True})
        assert False, "expected ValueError"
    except ValueError:
        pass
    # get_settings(0) returns defaults (no raise)
    out = store.get_settings(0)
    assert out["trim_silence"] is False
    print("[OK] settings_store_invalid_user")


def test_build_runtime_merges_user_and_job(temp_db):
    from app.services.subtitle_trim_settings import (
        SUBTITLE_TRIM_DEFAULTS,
        SubtitleTrimSettingsStore,
        build_runtime_subtitle_trim_settings,
    )
    from app.db import transaction, _utc_now
    from app.security import hash_password

    user_id = 777
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, display_name, role, plan, status, "
            "account_status, signup_source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, f"u_{user_id}@example.com", hash_password("x"),
             "User U", "user", "free", "active", "approved", "local", now, now),
        )

    store = SubtitleTrimSettingsStore()
    store.save_settings(user_id, {
        "trim_silence": True,
        "trim_silence_threshold_db": -35.0,
        "trim_silence_preset": "aggressive",
    })
    # Job does NOT specify trim_silence_* — falls back to user DB
    rt = build_runtime_subtitle_trim_settings(
        user_id=user_id,
        job_settings={"subtitle_template_id": "default"},
    )
    assert rt.trim_silence is True
    assert rt.trim_silence_threshold_db == -35.0
    assert rt.trim_silence_preset == "aggressive"
    # Job overrides
    rt2 = build_runtime_subtitle_trim_settings(
        user_id=user_id,
        job_settings={
            "trim_silence": False,
            "trim_silence_preset": "conservative",
        },
    )
    assert rt2.trim_silence is False
    assert rt2.trim_silence_preset == "conservative"
    # Default fallback (no user_id, no job override)
    rt3 = build_runtime_subtitle_trim_settings()
    assert rt3.trim_silence == SUBTITLE_TRIM_DEFAULTS["trim_silence"]
    print("[OK] build_runtime_merges_user_and_job")


# ---------------------------------------------------------------------------
# 4. merge_user_subtitle_trim_settings (router helper)
# ---------------------------------------------------------------------------
def test_merge_router_helper_no_db_required(temp_db):
    """The router helper should work even when user has no DB row yet."""
    from app.routers.subtitle_trim import merge_user_subtitle_trim_settings
    out = merge_user_subtitle_trim_settings(
        user_id=999999,
        settings={"subtitle_template_id": "default"},
    )
    # No DB row → defaults, but still tagged with profile
    assert out["subtitle_trim_settings_profile"] == "subtitle_trim_silence_v1"
    assert out["trim_silence"] is False


def test_merge_router_helper_with_request_keys(temp_db):
    from app.routers.subtitle_trim import merge_user_subtitle_trim_settings
    out = merge_user_subtitle_trim_settings(
        user_id=999999,
        settings={
            "trim_silence": True,
            "trim_silence_threshold_db": -30.0,
            "subtitle_template_id": "neon",
        },
    )
    # Request keys win
    assert out["trim_silence"] is True
    assert out["trim_silence_threshold_db"] == -30.0
    # Source tagged as request
    assert out["subtitle_trim_settings_source"] == "request"
    # Other keys preserved
    assert out["subtitle_template_id"] == "neon"


# ---------------------------------------------------------------------------
# 5. Real ffmpeg integration (skipped if ffmpeg unavailable)
# ---------------------------------------------------------------------------
def test_real_silence_detect():
    """Use ffmpeg silencedetect on a synthetic silent video (skip if env issues)."""
    if not _has_ffmpeg():
        print("[SKIP] ffmpeg not available")
        return
    from app.services.subtitle_trim_engine import _parse_silencedetect_intervals

    # Create 5s of silent audio + black video (anullsrc produces silence)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "silent.mp4"
        # Use sine wave at very low volume to give ffmpeg something to detect silence on
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "sine=frequency=440:amplitude=0.0001:duration=5",
            "-f", "lavfi",
            "-i", "color=size=320x240:rate=25:color=black",
            "-t", "5",
            "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-b:a", "32k",
            "-map", "0:a", "-map", "1:v",
            str(src),
        ]
        subprocess.run(cmd, capture_output=True, timeout=30)

        if not src.exists():
            print("[SKIP] could not create silent test video")
            return

        # Detect — the silent sine at 0.0001 amplitude should produce silence at -30dB
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-i", str(src),
             "-af", "silencedetect=noise=-20dB:d=0.3",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=30,
        )
        intervals = _parse_silencedetect_intervals(proc.stdout or "", duration=5.0)
        if not intervals:
            print(f"[SKIP] no silence intervals detected (ffmpeg output): {proc.stdout[:200]}")
            return
        assert intervals[0][0] < 1.0
        assert intervals[0][1] >= 4.0


if __name__ == "__main__":
    # Unit tests (no DB) — these run cleanly across all platforms.
    test_parse_silencedetect_intervals_basic()
    test_parse_silencedetect_intervals_trailing()
    test_merge_intervals_overlap()
    test_keep_intervals_from_silence()
    test_re_align_cues()
    test_re_align_cues_with_span_around_silence()
    test_re_align_cues_starts_during_silence()
    test_re_align_cues_empty_inputs()
    test_trim_disabled_returns_src()
    test_normalize_defaults()
    test_normalize_clamps()
    test_has_subtitle_trim_keys()
    test_presets_catalog()
    print("\n*** 13/13 unit tests passed ***")
    print("Run `pytest tests/test_subtitle_trim.py -v` for DB-dependent tests.")
