"""Test the retention sweep worker."""
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


def test_sweep_outputs_deletes_old_files(fresh_db):
    """Outputs older than `output_retention_minutes` are deleted."""
    from app.workers import retention
    out_root = Path(os.environ["APP_DATA_DIR"]) / "outputs" / "1" / "old_job"
    out_root.mkdir(parents=True, exist_ok=True)
    old_file = out_root / "video.mp4"
    old_file.write_bytes(b"x" * 1000)

    # Backdate the mtime to be older than retention (default 24h).
    old_time = time.time() - (48 * 3600)
    os.utime(out_root, (old_time, old_time))
    os.utime(old_file, (old_time, old_time))

    # Sanity: file is there before sweep.
    assert old_file.exists()

    summary = retention.sweep_outputs()
    assert summary["deleted"] >= 1
    assert not old_file.exists(), "old file should be deleted"


def test_sweep_outputs_keeps_recent_files(fresh_db):
    """Outputs newer than `output_retention_minutes` are kept."""
    from app.workers import retention
    out_root = Path(os.environ["APP_DATA_DIR"]) / "outputs" / "1" / "recent_job"
    out_root.mkdir(parents=True, exist_ok=True)
    recent_file = out_root / "video.mp4"
    recent_file.write_bytes(b"x" * 100)
    # mtime is "now" (file just created).

    summary = retention.sweep_outputs()
    assert summary["deleted"] == 0
    assert recent_file.exists(), "recent file must NOT be deleted"


def test_sweep_inputs_disabled_by_default(fresh_db):
    """`input_retention_hours=0` (default) means inputs are kept forever."""
    from app.workers import retention
    in_root = Path(os.environ["APP_DATA_DIR"]) / "uploads" / "1" / "old_upload"
    in_root.mkdir(parents=True, exist_ok=True)
    (in_root / "movie.mp4").write_bytes(b"x" * 100)
    old_time = time.time() - (365 * 24 * 3600)  # 1 year ago
    os.utime(in_root, (old_time, old_time))

    summary = retention.sweep_inputs()
    assert summary.get("disabled") is True
    assert (in_root / "movie.mp4").exists()


def test_sweep_inputs_with_retention_hours_set(fresh_db, monkeypatch):
    """When `input_retention_hours` is set, old inputs are deleted."""
    from app.workers import retention
    # Temporarily set retention to 1 hour.
    from app.config import settings
    monkeypatch.setattr(settings, "input_retention_hours", 1)

    in_root = Path(os.environ["APP_DATA_DIR"]) / "uploads" / "1" / "old_input"
    in_root.mkdir(parents=True, exist_ok=True)
    (in_root / "movie.mp4").write_bytes(b"x" * 100)
    old_time = time.time() - (24 * 3600)  # 1 day ago
    os.utime(in_root, (old_time, old_time))

    summary = retention.sweep_inputs()
    assert not summary.get("disabled")
    assert summary["deleted"] >= 1
    assert not (in_root / "movie.mp4").exists()


def test_run_all_combines(fresh_db):
    """run_all returns both outputs + inputs summary."""
    from app.workers import retention
    summary = retention.run_all()
    assert "outputs" in summary
    assert "inputs" in summary
    assert "ran_at" in summary


def test_sweep_handles_missing_directory_gracefully(fresh_db, tmp_path, monkeypatch):
    """If OUTPUT_DIR doesn't exist yet, sweep returns zeros without crashing."""
    from app.workers import retention
    # Point DATA_DIR at a path that has no outputs/ subdir.
    fake = tmp_path / "empty_data"
    fake.mkdir()
    monkeypatch.setattr("app.workers.retention.OUTPUT_DIR", fake / "outputs")
    summary = retention.sweep_outputs()
    assert summary == {"deleted": 0, "freed_bytes": 0, "skipped": 0}