"""REG-7: There is NO `job_outputs` table — retry must clear fields, not DELETE.

The 2026-08-09 retry-phase bug tried to `DELETE FROM job_outputs` which
failed because the table doesn't exist. The fix: clear the fields in `jobs`
table directly (e.g., `output_video_path = NULL`).
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
APP_DIR = REPO_ROOT / "app"

NONEXISTENT_TABLE = "job_outputs"


@pytest.mark.regression
def test_no_delete_from_job_outputs():
    """No code should DELETE FROM job_outputs (table doesn't exist)."""
    if not APP_DIR.exists():
        pytest.skip(f"{APP_DIR} not found")
    issues: list[str] = []
    for py in APP_DIR.rglob("*.py"):
        if "__pycache__" in str(py):
            continue
        src = py.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(src.splitlines(), 1):
            upper = line.upper()
            if "DELETE FROM" in upper and NONEXISTENT_TABLE.upper() in upper:
                issues.append(f"{py.relative_to(REPO_ROOT)}:{i}: {line.strip()[:100]}")
    assert not issues, (
        f"❌ Found DELETE FROM {NONEXISTENT_TABLE} — that table doesn't exist.\n"
        f"   Clear fields in 'jobs' table instead (REG-7, 2026-08-09).\n"
        + "\n".join(f"  {x}" for x in issues)
    )


@pytest.mark.regression
def test_no_insert_into_job_outputs():
    """No code should INSERT INTO job_outputs either."""
    if not APP_DIR.exists():
        pytest.skip(f"{APP_DIR} not found")
    issues: list[str] = []
    for py in APP_DIR.rglob("*.py"):
        if "__pycache__" in str(py):
            continue
        src = py.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(src.splitlines(), 1):
            upper = line.upper()
            if "INSERT INTO" in upper and NONEXISTENT_TABLE.upper() in upper:
                issues.append(f"{py.relative_to(REPO_ROOT)}:{i}: {line.strip()[:100]}")
    assert not issues, (
        f"❌ Found INSERT INTO {NONEXISTENT_TABLE} — that table doesn't exist.\n"
        f"   Use the 'jobs' table fields (REG-7).\n"
        + "\n".join(f"  {x}" for x in issues)
    )
