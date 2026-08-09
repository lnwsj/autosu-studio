"""Pytest configuration for AutoSu Studio E2E tests.

Provides:
- `e2e_url` fixture: base URL (from AUTOSU_E2E_URL env or default)
- `headless` fixture: whether to run headless
- `screenshot_dir` fixture: where to save screenshots
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

API_BASE_DEFAULT = "https://freesub.cutdee.com"
SCREENSHOTS_DIR = Path(__file__).parent / "screenshots"


@pytest.fixture(scope="session")
def e2e_url() -> str:
    return os.environ.get("AUTOSU_E2E_URL", API_BASE_DEFAULT)


@pytest.fixture(scope="session")
def headless() -> bool:
    return os.environ.get("AUTOSU_E2E_HEADLESS", "1") == "1"


@pytest.fixture(autouse=True)
def screenshot_dir(request):
    """Per-test screenshot directory, cleaned before each test."""
    test_name = request.node.name
    test_dir = SCREENSHOTS_DIR / test_name
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True, exist_ok=True)
    return test_dir
