"""
AutoSu Studio — production entrypoint.

Run:
    python main.py
or:
    APP_PORT=55501 python main.py
"""
from __future__ import annotations

import os

import uvicorn


if __name__ == "__main__":
    host = os.getenv("APP_HOST", "0.0.0.0")
    port = int(os.getenv("APP_PORT", "55501"))
    reload = os.getenv("APP_RELOAD", "0").lower() in {"1", "true", "yes", "on"}
    proxy_headers = os.getenv("APP_PROXY_HEADERS", "0").lower() in {"1", "true", "yes", "on"}
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=reload,
        log_level="info",
        proxy_headers=proxy_headers,
        forwarded_allow_ips=os.getenv("APP_FORWARDED_ALLOW_IPS", "127.0.0.1,::1") if proxy_headers else None,
    )
