"""Shared pytest fixtures for AutoSu Studio — all 5 layers.

Layered approach:
- L1 unit: pure functions, no fixtures needed
- L2 api: uses `client` (httpx + ASGITransport, no real server)
- L3 e2e: uses `e2e_url` (Playwright against real URL)
- L4 smoke: uses `e2e_url` (against prod, must pass post-deploy)
- L5 regression: mixed (some unit, some api, some e2e)
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import AsyncGenerator, Generator

import pytest

# -----------------------------------------------------------------------------
# Paths / config
# -----------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOTS_DIR = REPO_ROOT / "tests" / "screenshots"
FIXTURE_VIDEO_DIR = REPO_ROOT / "tests" / "fixtures" / "videos"

API_BASE_DEFAULT = os.environ.get("AUTOSU_E2E_URL", "https://freesub.cutdee.com")
DATABASE_URL = os.environ.get("AUTOSU_DATABASE_URL", "")  # MySQL for prod verification


# -----------------------------------------------------------------------------
# L2 API — in-process httpx client (no real server, fast)
# -----------------------------------------------------------------------------

@pytest.fixture
def client():
    """httpx + ASGITransport against the FastAPI app, no port binding.

    Usage:
        def test_health(client):
            r = client.get("/api/healthz")
            assert r.status_code == 200
    """
    try:
        from httpx import ASGITransport, AsyncClient
        from app.main import app

        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://testserver", timeout=30)
    except ImportError as e:
        pytest.skip(f"httpx or app.main not importable: {e}")


# -----------------------------------------------------------------------------
# L3/L4 E2E — real URL + Playwright
# -----------------------------------------------------------------------------

@pytest.fixture(scope="session")
def e2e_url() -> str:
    """Base URL for E2E tests (freesub by default)."""
    return os.environ.get("AUTOSU_E2E_URL", API_BASE_DEFAULT)


@pytest.fixture(scope="session")
def headless() -> bool:
    """Whether to run Playwright in headless mode."""
    return os.environ.get("AUTOSU_E2E_HEADLESS", "1") == "1"


@pytest.fixture(scope="session")
def chromium_path() -> str:
    """Path to Chromium binary (chromium-1223 NOT chromium_headless_shell-1234).

    REG-15: default Playwright path is missing on this system.
    """
    p = os.environ.get(
        "CHROMIUM_PATH",
        "/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome",
    )
    if not Path(p).exists():
        pytest.skip(f"Chromium not found at {p} — install via `playwright install chromium`")
    return p


@pytest.fixture(autouse=True)
def screenshot_dir(request):
    """Per-test screenshot directory, cleaned before each test."""
    test_name = request.node.name
    test_dir = SCREENSHOTS_DIR / test_name
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True, exist_ok=True)
    return test_dir


# -----------------------------------------------------------------------------
# Test data — tiny video fixture (auto-generated via ffmpeg)
# -----------------------------------------------------------------------------

@pytest.fixture(scope="session")
def tiny_video_path() -> Path:
    """A 1MB 5-second 480p MP4 generated via ffmpeg, cached on disk.

    REG-14: ffmpeg tmp files must keep .mp4 ext.
    """
    FIXTURE_VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    p = FIXTURE_VIDEO_DIR / "tiny_5s_480p.mp4"
    if p.exists() and p.stat().st_size > 100_000:
        return p

    import subprocess
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=duration=5:size=640x480:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "64k",
        str(p.with_suffix(".tmp.mp4")),  # REG-14: keep .mp4 ext
    ], check=True, capture_output=True)
    p.with_suffix(".tmp.mp4").rename(p)
    return p


# -----------------------------------------------------------------------------
# Skip markers
# -----------------------------------------------------------------------------

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line(
        "markers", "requires_gpu: test needs CUDA/GPU (skip on CPU-only)"
    )
    config.addinivalue_line(
        "markers", "requires_pathumma: test needs Pathumma model loaded (slow first call)"
    )
    config.addinivalue_line(
        "markers", "requires_mysql: test needs MySQL connection (set AUTOSU_DATABASE_URL)"
    )
    config.addinivalue_line(
        "markers", "requires_prod: test must run against production URL (L4 smoke)"
    )
