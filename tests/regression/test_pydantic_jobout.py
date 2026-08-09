"""REG-5: JobOut is Pydantic BaseModel — code must use getattr() not .get().

The 2026-08-09 retry-phase bug was caused by `job.get("attr", default)`
failing on Pydantic models. Use `getattr(job, "attr", default)` instead.

This test scopes to the `crud.py` file (where the bug was) and looks for
`.get(` on a variable that looks like a JobOut instance. Other files use
`data.get(...)` on dicts which is fine.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
APP_DIR = REPO_ROOT / "app"
JOBS_ROUTERS = APP_DIR / "routers" / "jobs"

# Variables that likely hold JobOut instances (NOT 'r' which is a row dict)
JOBOUT_VARS = re.compile(r"\b(job|job_out|jobout|pydantic_job)\.get\(")


@pytest.mark.regression
def test_no_dict_get_on_jobout_in_crud():
    """crud.py must use getattr() not .get() on JobOut variables."""
    crud = JOBS_ROUTERS / "crud.py"
    if not crud.exists():
        pytest.skip("crud.py not found")
    src = crud.read_text(encoding="utf-8", errors="ignore")
    issues: list[str] = []
    for i, line in enumerate(src.splitlines(), 1):
        if line.strip().startswith("#"):
            continue
        if JOBOUT_VARS.search(line):
            issues.append(f"crud.py:{i}: {line.strip()[:100]}")
    assert not issues, (
        "❌ crud.py uses .get() on a JobOut variable — use getattr() instead.\n"
        "   (REG-5, 2026-08-09 retry-phase bug)\n"
        + "\n".join(f"  {x}" for x in issues)
    )


@pytest.mark.regression
def test_crud_uses_getattr_somewhere():
    """crud.py should use getattr() at least once (sanity check)."""
    crud = JOBS_ROUTERS / "crud.py"
    if not crud.exists():
        pytest.skip("crud.py not found")
    src = crud.read_text(encoding="utf-8", errors="ignore")
    assert "getattr(" in src, (
        "❌ crud.py should use getattr() for Pydantic fields (REG-5, 2026-08-09)"
    )

