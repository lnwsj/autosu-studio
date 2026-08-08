"""FFmpeg path resolution — locate ffmpeg/ffprobe binaries.

Public API:
- ``get_ffmpeg_path()`` — absolute path to ffmpeg executable
- ``get_ffprobe_path()`` — absolute path to ffprobe executable
- ``set_runtime_paths(ffmpeg, ffprobe)`` — override at runtime (used by tests)

Resolution order (first match wins):
1. Runtime override (set by ``set_runtime_paths``)
2. App settings (JSON file with ``ffmpeg_path`` / ``ffprobe_path`` keys)
3. imageio-ffmpeg bundled binary
4. Bundled binary next to the running executable
5. System PATH (``"ffmpeg"`` / ``"ffprobe"``)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from .._compat import get_exe_name, get_settings_file


# Path to settings file (unified for dev/frozen builds)
SETTINGS_FILE = get_settings_file()
_RUNTIME_FFMPEG_PATH: Optional[str] = None
_RUNTIME_FFPROBE_PATH: Optional[str] = None


def _normalize_path(raw: str) -> str:
    if not raw:
        return ""
    return os.path.expanduser(os.path.expandvars(raw.strip()))


def set_runtime_paths(ffmpeg_path: str = "", ffprobe_path: str = "") -> None:
    """Override ffmpeg/ffprobe paths at runtime (used by tests)."""
    global _RUNTIME_FFMPEG_PATH, _RUNTIME_FFPROBE_PATH
    if ffmpeg_path:
        _RUNTIME_FFMPEG_PATH = _normalize_path(ffmpeg_path)
    if ffprobe_path:
        _RUNTIME_FFPROBE_PATH = _normalize_path(ffprobe_path)


def _load_settings() -> dict:
    try:
        import json as _json
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return _json.load(f)
    except Exception:
        pass
    return {}


def _candidate_paths(exe_name: str):
    """Yield candidate absolute paths for ``exe_name`` (ffmpeg or ffprobe).

    Order: system PATH, imageio-ffmpeg bundle, frozen-build bundle, dev bundle.
    """
    out = []
    # 1) imageio-ffmpeg (bundled binary, works without system install)
    try:
        import imageio_ffmpeg
        out.append(Path(imageio_ffmpeg.get_ffmpeg_exe()))
    except Exception:
        pass
    # 2) Frozen build: binary next to sys.executable
    if getattr(sys, "frozen", False):
        out.append(Path(sys.executable).parent / exe_name)
        out.append(Path(sys.executable).parent / f"{exe_name}.exe")
    # 3) Dev: same dir as sys.executable (e.g. .venv/bin/)
    out.append(Path(sys.executable).parent / exe_name)
    out.append(Path(sys.executable).parent / f"{exe_name}.exe")
    # 4) System PATH
    from shutil import which
    found = which(exe_name)
    if found:
        out.append(Path(found))
    return out


def get_ffmpeg_path() -> str:
    """Get ffmpeg executable path from settings or fallback locations."""
    if _RUNTIME_FFMPEG_PATH:
        return _RUNTIME_FFMPEG_PATH
    settings = _load_settings()
    custom_path = settings.get("ffmpeg_path") or ""
    if custom_path and os.path.isfile(custom_path):
        print(f"[DEBUG] Using ffmpeg from settings: {custom_path}")
        return custom_path
    # Try imageio-ffmpeg first (most portable)
    try:
        import imageio_ffmpeg
        imageio_path = imageio_ffmpeg.get_ffmpeg_exe()
        if imageio_path and os.path.isfile(imageio_path):
            print(f"[DEBUG] Using ffmpeg from imageio-ffmpeg: {imageio_path}")
            return imageio_path
    except Exception:
        pass
    # Then look for bundled binary
    for cand in _candidate_paths(get_exe_name("ffmpeg")):
        if cand.exists():
            print(f"[DEBUG] Using ffmpeg bundled: {cand}")
            return str(cand)
    # Fallback: system PATH
    print(f"[DEBUG] Using ffmpeg from system PATH (settings file: {SETTINGS_FILE}, exists: {SETTINGS_FILE.exists()})")
    return "ffmpeg"


def get_ffprobe_path() -> str:
    """Get ffprobe executable path from settings or fallback locations."""
    if _RUNTIME_FFPROBE_PATH:
        return _RUNTIME_FFPROBE_PATH
    settings = _load_settings()
    custom_path = settings.get("ffprobe_path") or ""
    if custom_path and os.path.isfile(custom_path):
        print(f"[DEBUG] Using ffprobe from settings: {custom_path}")
        return custom_path
    # Auto-detect from runtime ffmpeg (ffprobe lives next to ffmpeg usually)
    try:
        runtime_ffmpeg = get_ffmpeg_path()
        if runtime_ffmpeg and runtime_ffmpeg != "ffmpeg":
            # try same dir + ffprobe
            runtime_probe = str(Path(runtime_ffmpeg).parent / "ffprobe")
            if os.path.isfile(runtime_probe):
                print(f"[DEBUG] Using ffprobe auto-detected from runtime ffmpeg: {runtime_probe}")
                return runtime_probe
            runtime_probe = str(Path(runtime_ffmpeg).parent / "ffprobe.exe")
            if os.path.isfile(runtime_probe):
                print(f"[DEBUG] Using ffprobe auto-detected from runtime ffmpeg: {runtime_probe}")
                return runtime_probe
    except Exception:
        pass
    # Look for bundled binary
    for cand in _candidate_paths(get_exe_name("ffprobe")):
        if cand.exists():
            print(f"[DEBUG] Using ffprobe bundled: {cand}")
            return str(cand)
    print(f"[DEBUG] Using ffprobe from system PATH (settings file: {SETTINGS_FILE}, exists: {SETTINGS_FILE.exists()})")
    return "ffprobe"
