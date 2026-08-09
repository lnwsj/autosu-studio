"""REG-6: MySQL column for output zip is `output_zip_path` NOT `total_zip_path`.

The 2026-08-09 retry-phase bug used `total_zip_path` in a SQL UPDATE
which doesn't exist in the MySQL schema. The correct column is `output_zip_path`.

Note: `total_zip_path` IS allowed as a Pydantic field name (in-memory
attribute on the Job model). What we forbid is using it in a SQL/ORM
operation that targets MySQL.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
APP_DIR = REPO_ROOT / "app"

WRONG_COLUMN = "total_zip_path"  # the bug — must never appear in SQL
RIGHT_COLUMN = "output_zip_path"  # the correct MySQL column

# Patterns that indicate SQL/ORM operations
SQL_PATTERNS = [
    re.compile(r"\bUPDATE\b", re.IGNORECASE),
    re.compile(r"\bSELECT\b.*\bFROM\s+jobs\b", re.IGNORECASE),
    re.compile(r"\bINSERT\s+INTO\s+jobs\b", re.IGNORECASE),
    re.compile(r"\.execute\("),  # raw cursor.execute
    re.compile(r"jobs\.c\."),
    re.compile(r"jobs\.__table__"),
    re.compile(r"jobs\["),
]


@pytest.mark.regression
def test_no_total_zip_path_in_sql():
    """`total_zip_path` must not appear in any SQL/ORM operation on jobs table."""
    if not APP_DIR.exists():
        pytest.skip(f"{APP_DIR} not found")
    issues: list[str] = []
    for py in APP_DIR.rglob("*.py"):
        if "__pycache__" in str(py):
            continue
        src = py.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(src.splitlines(), 1):
            if WRONG_COLUMN not in line:
                continue
            if line.strip().startswith("#"):
                continue
            # Check if this line is a SQL/ORM context
            is_sql = any(p.search(line) for p in SQL_PATTERNS)
            # Or: check surrounding 5 lines for SQL keywords
            if not is_sql:
                lines = src.splitlines()
                window = "\n".join(lines[max(0, i - 3):min(len(lines), i + 3)])
                is_sql = any(p.search(window) for p in SQL_PATTERNS)
            if is_sql:
                issues.append(f"{py.relative_to(REPO_ROOT)}:{i}: {line.strip()[:100]}")
    assert not issues, (
        f"❌ Found SQL references to '{WRONG_COLUMN}' — that column doesn't exist in MySQL.\n"
        f"   Use '{RIGHT_COLUMN}' instead (REG-6, 2026-08-09 retry-phase bug).\n"
        + "\n".join(f"  {x}" for x in issues)
    )


@pytest.mark.regression
@pytest.mark.requires_mysql
def test_output_zip_path_column_exists_in_mysql():
    """Verify `output_zip_path` exists in MySQL jobs table (requires prod DB)."""
    from tests.helpers.db import assert_mysql_column_exists
    assert_mysql_column_exists("jobs", "output_zip_path")

