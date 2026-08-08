"""AutoSu Studio — onefile launcher.

This is the entry-point compiled into AutoSuStudio.exe by PyInstaller.

Behavior:
  1. Locate a bundled .venv next to (or under) the .exe
     - <exe_dir>/.venv/Scripts/python.exe           (exe inside dist_exe/)
     - <exe_dir>/../.venv/Scripts/python.exe        (exe next to project)
     - <exe_dir>/../../dist_exe/.venv/Scripts/...   (exe inside build dir)
  2. Spawn it with main.py (or launcher.py)
  3. Open the user's browser after a short delay
  4. Block until the spawned process exits
  5. Forward exit code

The exe is intentionally small (~10-15 MB). Heavy ML libs (torch, whisper,
transformers) stay in the bundled .venv — this keeps the exe fast to
build and reliable across machines. The user gets a single AutoSuStudio.exe
that they can double-click to start, paired with a dist_exe/ folder that
holds the venv + models.
"""
from __future__ import annotations

import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


# Known insecure shipped-default secrets that the launcher will replace
# automatically on first run. Matches the blocklist in app/config.py.
_INSECURE_DIST_SECRETS = frozenset(
    {
        "autosu-studio-change-me-in-production",
        "change-me-in-prod-32chars-min",
        "change-me-on-first-run",
        "change-me-on-first-run-please",
        "change-me-on-first-run-please-this-is-not-secure",
        "secret",
        "changeme",
    }
)


def ensure_dist_secret(env_file: Path) -> bool:
    """If the dist_exe .env has a shipped-default APP_AUTH_SECRET, replace it
    with a freshly-generated random secret. Returns True if the file was
    rewritten.

    This is the line of defence for the portable bundle: every copy of
    dist_exe/ used to share the same JWT signing key (baked into .env).
    Replacing it on first launch means each installation has its own.
    """
    if not env_file.exists() or not env_file.is_file():
        return False
    try:
        original = env_file.read_text(encoding="utf-8")
    except Exception:
        return False
    # Find APP_AUTH_SECRET=... (case-insensitive, allow trailing spaces).
    match = re.search(r"(?im)^(\s*APP_AUTH_SECRET\s*=\s*)([^\s#]+)", original)
    if not match:
        return False
    current = match.group(2).strip().strip('"').strip("'")
    if current.lower() not in _INSECURE_DIST_SECRETS:
        return False  # user already set their own secret — leave it alone
    new_secret = secrets.token_urlsafe(48)
    replaced = re.sub(
        r"(?im)^(\s*APP_AUTH_SECRET\s*=\s*)([^\s#]+)",
        lambda m: f"{m.group(1)}{new_secret}",
        original,
        count=1,
    )
    try:
        env_file.write_text(replaced, encoding="utf-8")
        print(f"[ok] generated fresh APP_AUTH_SECRET in {env_file}")
        return True
    except Exception as exc:
        print(f"[warn] could not refresh APP_AUTH_SECRET: {exc}")
        return False


def find_python() -> Path | None:
    """Locate python.exe in the bundled .venv.

    Search order:
      1. <exe_dir>/.venv/Scripts/python.exe
      2. <exe_dir>/.venv/bin/python (Linux/macOS — for cross-build testing)
      3. <exe_dir>/../.venv/Scripts/python.exe
      4. <exe_dir>/../.venv/bin/python
      5. <exe_dir>/../../dist_exe/.venv/Scripts/python.exe
      6. <exe_dir>/dist_exe/.venv/Scripts/python.exe
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
    else:
        # Running from source (debug)
        exe_dir = Path(__file__).resolve().parent

    is_win = sys.platform == "win32"
    scripts_subdir = "Scripts" if is_win else "bin"
    py_name = "python.exe" if is_win else "python"

    candidates = [
        exe_dir / ".venv" / scripts_subdir / py_name,
        exe_dir / ".." / ".venv" / scripts_subdir / py_name,
        exe_dir / ".." / ".." / "dist_exe" / ".venv" / scripts_subdir / py_name,
        exe_dir / "dist_exe" / ".venv" / scripts_subdir / py_name,
        exe_dir / ".." / "dist_exe" / ".venv" / scripts_subdir / py_name,
    ]

    for cand in candidates:
        if cand.exists():
            return cand.resolve()
    return None


def find_main_py(python_path: Path) -> Path | None:
    """Find main.py near the python executable."""
    candidates = [
        python_path.parent.parent.parent / "main.py",   # <venv>/.. /..
        python_path.parent.parent.parent / "launcher.py",
    ]
    for cand in candidates:
        if cand.exists():
            return cand.resolve()
    return None


def free_port() -> int:
    """Pick a free localhost port (prefer APP_PORT env if set)."""
    env_port = int(os.getenv("APP_PORT", "0") or 0)
    if env_port:
        return env_port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def open_browser(url: str, delay: float = 2.5) -> None:
    def _go():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def show_error(msg: str) -> None:
    """Show a friendly error message. Uses GUI popup on Windows if available."""
    print("=" * 60)
    print(" AutoSu Studio — ERROR")
    print("=" * 60)
    print(msg)
    print()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "AutoSu Studio", 0x10)
        except Exception:
            pass
    print("Press Enter to close.")
    try:
        input()
    except Exception:
        pass


def main() -> int:
    # Locate bundled python
    python = find_python()
    if not python:
        show_error(
            "Could not find a bundled Python environment.\n\n"
            "Expected to find .venv/Scripts/python.exe next to this .exe\n"
            "(or in a dist_exe/ subfolder).\n\n"
            "Make sure the dist_exe folder is intact."
        )
        return 1

    # Locate main.py
    main_py = find_main_py(python)
    if not main_py:
        show_error(
            f"Found Python at:\n  {python}\n\n"
            "But could not find main.py next to it.\n"
            "Make sure dist_exe/main.py exists."
        )
        return 2

    # Set working directory to where main.py lives
    cwd = main_py.parent

    # SECURITY (2026-08-08): every shipped copy of dist_exe/ used to share
    # the same APP_AUTH_SECRET (baked into .env). Replace it on first run so
    # each installation has its own. Skip if the user already set a custom one.
    if getattr(sys, "frozen", False):
        try:
            ensure_dist_secret(cwd / ".env")
        except Exception as exc:
            print(f"[warn] ensure_dist_secret failed: {exc}")

    # Use bundled ffmpeg if present (next to exe)
    exe_dir = python.parent.parent.parent  # <venv>/.. /..
    ffmpeg_dir = exe_dir / "ffmpeg"
    if (ffmpeg_dir / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")).exists():
        os.environ["APP_FFMPEG_PATH"] = str(ffmpeg_dir / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"))
        os.environ["APP_FFPROBE_PATH"] = str(ffmpeg_dir / ("ffprobe.exe" if sys.platform == "win32" else "ffprobe"))

    # Local caches (don't pollute user's home)
    for var in ("HF_HOME", "TRANSFORMERS_CACHE", "XDG_CACHE_HOME", "TRITON_CACHE_DIR"):
        if var not in os.environ:
            os.environ[var] = str(cwd / "data" / "cache" / var.lower())

    # Determine port + URL
    port = free_port()
    os.environ["APP_PORT"] = str(port)
    os.environ["APP_HOST"] = "127.0.0.1"
    url = f"http://127.0.0.1:{port}"

    # Banner
    print("=" * 60)
    print(" AutoSu Studio")
    print("=" * 60)
    print(f"  exe:     {sys.executable}")
    print(f"  python:  {python}")
    print(f"  main:    {main_py}")
    print(f"  url:     {url}")
    print(f"  data:    {cwd / 'data'}")
    print("=" * 60)
    print(" Starting server... (Ctrl-C to stop)")
    print()

    # Open browser shortly after start
    open_browser(url, delay=2.5)

    # Spawn the actual server
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    try:
        rc = subprocess.call(
            [str(python), str(main_py)],
            cwd=str(cwd),
            env=env,
        )
        return rc
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        show_error(f"Failed to start server:\n{e}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
