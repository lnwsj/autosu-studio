"""Entry point: python -m clipforge_backend."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .app import create_app
from .config import get_settings


def main() -> int:
    parser = argparse.ArgumentParser(prog="clipforge-backend")
    parser.add_argument("--host", default=None, help="Bind host (default from env)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default from env)")
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--ffmpeg", default=None, help="Path to ffmpeg binary")
    parser.add_argument("--ffprobe", default=None, help="Path to ffprobe binary")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    settings = get_settings()
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    if args.ffmpeg:
        settings.ffmpeg_path = args.ffmpeg
    if args.ffprobe:
        settings.ffprobe_path = args.ffprobe

    app = create_app(settings)

    import uvicorn
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=args.log_level.lower(),
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
