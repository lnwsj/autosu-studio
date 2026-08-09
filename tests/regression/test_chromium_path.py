"""REG-15: Playwright needs `executable_path=CHROMIUM_PATH`, not default.

The default `chromium_headless_shell-1234` is missing on this system.
The correct binary is at `/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome`.

All E2E tests must set `executable_path=CHROMIUM_PATH` in their browser launch.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
E2E_DIR = REPO_ROOT / "tests" / "e2e"


@pytest.mark.regression
def test_chromium_1223_exists():
    """Verify the chromium-1223 binary exists."""
    p = Path("/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome")
    if not p.exists():
        pytest.skip(f"Chromium 1223 not at {p} (test machine may differ)")
    assert p.is_file(), f"❌ {p} exists but is not a file"
    assert p.stat().st_size > 10_000_000, f"❌ {p} too small ({p.stat().st_size} bytes)"


@pytest.mark.regression
def test_e2e_tests_use_executable_path():
    """Every E2E test that launches Playwright must use executable_path=CHROMIUM_PATH."""
    if not E2E_DIR.exists():
        pytest.skip(f"{E2E_DIR} not found")
    issues: list[str] = []
    for f in E2E_DIR.glob("test_*.py"):
        src = f.read_text(encoding="utf-8", errors="ignore")
        if "playwright" not in src.lower() and "chromium" not in src.lower():
            continue
        if "launch" in src and "executable_path" not in src:
            # OK if it uses CHROMIUM_PATH env var helper, or sets it via fixture
            if "CHROMIUM_PATH" not in src and "chromium_path" not in src:
                issues.append(f"{f.name}: launches browser without executable_path")
    assert not issues, (
        "❌ E2E tests launching browser must set executable_path=CHROMIUM_PATH:\n"
        + "\n".join(f"  {x}" for x in issues)
    )


@pytest.mark.regression
def test_e2e_tests_use_domcontentloaded():
    """E2E tests going to job-detail pages must use 'domcontentloaded' (WebSocket).

    networkidle fails on WebSocket pages because the connection never goes idle.
    This is a hard rule (REG-3 / pattern doc).

    Pages WITHOUT WebSocket (home, /jobs list, /normalize) can use networkidle.
    Pages WITH WebSocket (/jobs/{id}) must use domcontentloaded.
    """
    if not E2E_DIR.exists():
        pytest.skip(f"{E2E_DIR} not found")
    issues: list[str] = []
    for f in E2E_DIR.glob("test_*.py"):
        src = f.read_text(encoding="utf-8", errors="ignore")
        if "wait_until" not in src or "networkidle" not in src:
            continue
        for i, line in enumerate(src.splitlines(), 1):
            if "networkidle" not in line:
                continue
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Only flag if the goto URL contains /jobs/{id} (WS page)
            # Look at this line and the previous 3 lines for the goto URL
            lines = src.splitlines()
            window = "\n".join(lines[max(0, i - 3):i + 1])
            if re.search(r"/jobs/[\"']?\w+", window) and "networkidle" in line:
                issues.append(f"{f.name}:{i}: {stripped[:80]}")
    assert not issues, (
        "❌ E2E tests going to /jobs/{id} must use wait_until='domcontentloaded' "
        "(WebSocket prevents idle). /jobs list and home are OK with networkidle.\n"
        + "\n".join(f"  {x}" for x in issues)
    )
