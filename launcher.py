"""AutoSu Studio — onefile launcher entry.

When the bundled .exe starts, this script:
  1. Starts the FastAPI app via uvicorn (in-process)
  2. Opens the user's default browser to the UI
  3. Stops gracefully on Ctrl-C / window close
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Importing the app package up-front helps PyInstaller's static analysis
# find the whole `app.*` tree (routers, services, models, workers).
import app  # noqa: F401  (side-effect import — registers FastAPI routes)
import app.main  # noqa: F401  (so the ASGI app object is loadable)


def _free_port() -> int:
    """Pick a free localhost port (prefer APP_PORT env if set)."""
    env_port = int(os.getenv("APP_PORT", "0") or 0)
    if env_port:
        return env_port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _open_browser(url: str, delay: float = 2.0) -> None:
    """Open the URL in the default browser after a short delay."""
    def _go():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def main() -> int:
    # Resolve a port; default to 55501 to match the dev server.
    port = int(os.getenv("APP_PORT", "55501") or 55501)
    host = os.getenv("APP_HOST", "127.0.0.1")  # bind to localhost in onefile mode
    os.environ["APP_HOST"] = host
    os.environ["APP_PORT"] = str(port)

    # Make sure uvicorn picks up the right factory.
    url = f"http://{host}:{port}"

    # Print a friendly banner.
    exe_name = Path(sys.executable).name
    print("=" * 60)
    print(f" AutoSu Studio — bundled server")
    print(f"   exe:    {exe_name}")
    print(f"   url:    {url}")
    print(f"   data:   {Path(sys.executable).parent / 'data'}")
    print("=" * 60)
    print(" Press Ctrl-C to stop.")
    print()

    # Open browser shortly after the server starts.
    _open_browser(url, delay=2.0)

    # Run uvicorn programmatically.
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        log_level="info",
        reload=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
