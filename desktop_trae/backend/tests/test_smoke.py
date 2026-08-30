"""Smoke tests — verify backend boots and healthz responds."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from clipforge_backend.app import create_app
from clipforge_backend.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        host="127.0.0.1",
        port=0,
        data_dir=tmp_path / "data",
        whisper_model="tiny",
        cors_origins="*",
    )


@pytest.fixture
async def client(settings):
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            yield c


@pytest.mark.asyncio
async def test_healthz(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_runtime(client):
    resp = await client.get("/runtime")
    assert resp.status_code == 200
    data = resp.json()
    assert "whisper_model" in data
    assert "version" in data


@pytest.mark.asyncio
async def test_jobs_empty(client):
    resp = await client.get("/jobs")
    assert resp.status_code == 200
    assert resp.json() == {"jobs": []}
