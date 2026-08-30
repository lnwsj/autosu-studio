#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FFmpeg Utilities
================
FFmpeg command execution and video probing
"""

import logging
import subprocess
import json
import sys
import os
import signal
import threading
import time
from collections import deque
from pathlib import Path
from typing import Tuple, Optional
from ._compat import VideoInfo, get_exe_name, get_settings_file
from .ffmpeg_guard import acquire_ffmpeg_slot

# M14: dedicated logger so ffmpeg diagnostics flow through the configured
# logging pipeline (timestamps, levels, file/handler config) rather than
# bare stdout. Existing `print(...)` calls in this module are kept as
# fallback but should be migrated to logger.debug().
_logger = logging.getLogger("autosu.ffmpeg")

# Path to settings file (unified for dev/frozen builds)
SETTINGS_FILE = get_settings_file()
_RUNTIME_FFMPEG_PATH: Optional[str] = None
_RUNTIME_FFPROBE_PATH: Optional[str] = None
_NVENC_ENCODERS = {"h264_nvenc", "hevc_nvenc", "av1_nvenc"}
_VIDEO_EXTS = (
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".mts", ".flv", ".wmv"
)


def _normalize_path(raw: str) -> str:
    """Normalize user-entered executable path."""
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        return ""
    text = os.path.expandvars(os.path.expanduser(text))
    return str(Path(text))


def set_runtime_paths(ffmpeg_path: str = "", ffprobe_path: str = "") -> None:
    """Set process-level ffmpeg/ffprobe path overrides.

    Used by Settings UI so path selection works immediately even if
    writing json settings fails due to directory permissions.
    """
    global _RUNTIME_FFMPEG_PATH, _RUNTIME_FFPROBE_PATH
    ffmpeg_norm = _normalize_path(ffmpeg_path)
    ffprobe_norm = _normalize_path(ffprobe_path)
    _RUNTIME_FFMPEG_PATH = ffmpeg_norm if ffmpeg_norm else None
    _RUNTIME_FFPROBE_PATH = ffprobe_norm if ffprobe_norm else None


def _load_settings() -> dict:
    """Load settings from JSON file."""
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _candidate_paths(exe_name: str):
    """Yield possible executable locations in order of priority."""
    # 1) Beside the compiled exe (portable one-folder install)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        yield exe_dir / exe_name
        yield exe_dir / "bin" / exe_name
        yield exe_dir / "ffmpeg" / exe_name
        yield exe_dir / "ffmpeg" / "bin" / exe_name

        # PyInstaller one-file extraction dir
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            base = Path(meipass)
            yield base / exe_name
            yield base / "bin" / exe_name
            yield base / "ffmpeg" / exe_name
            yield base / "ffmpeg" / "bin" / exe_name

    # 2) Source run (repo root + package root)
    package_dir = Path(__file__).resolve().parent.parent  # app_new_refacter/
    repo_root = package_dir.parent
    yield repo_root / exe_name
    yield repo_root / "bin" / exe_name
    yield repo_root / "ffmpeg" / exe_name
    yield repo_root / "ffmpeg" / "bin" / exe_name
    yield package_dir / exe_name
    yield package_dir / "ffmpeg" / exe_name

    # Common global install locations. This is especially useful on macOS
    # app launches where PATH may not include Homebrew directories.
    yield Path("/opt/homebrew/bin") / exe_name
    yield Path("/usr/local/bin") / exe_name
    yield Path("/opt/local/bin") / exe_name
    yield Path("/usr/bin") / exe_name


def get_ffmpeg_path() -> str:
    """Get ffmpeg executable path from settings or fallback locations."""
    # 0) Runtime override (selected in UI during current session)
    runtime_ffmpeg = _normalize_path(_RUNTIME_FFMPEG_PATH or "")
    if runtime_ffmpeg and Path(runtime_ffmpeg).exists():
        _logger.debug(f"Using ffmpeg runtime override: {runtime_ffmpeg}")
        return runtime_ffmpeg

    settings = _load_settings()
    custom_path = _normalize_path(settings.get("ffmpeg_path", ""))

    # 1) User-specified path
    if custom_path:
        if Path(custom_path).exists():
            _logger.debug(f"Using ffmpeg from settings: {custom_path}")
            return custom_path
        _logger.debug(f"FFmpeg path not found: {custom_path}, trying bundled/system fallbacks")

    # 2) Bundled exe / onefile extraction / source root
    for cand in _candidate_paths(get_exe_name("ffmpeg")):
        if cand.exists():
            _logger.debug(f"Using ffmpeg bundled: {cand}")
            return str(cand)

    # 3) Python package bundled binary (common in dev environments)
    try:
        import imageio_ffmpeg

        imageio_ffmpeg_path = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if imageio_ffmpeg_path.exists():
            _logger.debug(f"Using ffmpeg from imageio-ffmpeg: {imageio_ffmpeg_path}")
            return str(imageio_ffmpeg_path)
    except Exception:
        pass

    # 4) System PATH
    _logger.info("Using ffmpeg from system PATH")
    return "ffmpeg"


def get_ffprobe_path() -> str:
    """Get ffprobe executable path from settings or use system PATH."""
    # 0) Runtime override
    runtime_ffprobe = _normalize_path(_RUNTIME_FFPROBE_PATH or "")
    if runtime_ffprobe and Path(runtime_ffprobe).exists():
        _logger.debug(f"Using ffprobe runtime override: {runtime_ffprobe}")
        return runtime_ffprobe

    runtime_ffmpeg = _normalize_path(_RUNTIME_FFMPEG_PATH or "")
    if runtime_ffmpeg:
        runtime_probe = Path(runtime_ffmpeg).parent / get_exe_name("ffprobe")
        if runtime_probe.exists():
            _logger.debug(f"Using ffprobe auto-detected from runtime ffmpeg: {runtime_probe}")
            return str(runtime_probe)

    settings = _load_settings()
    custom_path = _normalize_path(settings.get("ffprobe_path", ""))
    if custom_path and Path(custom_path).exists():
        _logger.debug(f"Using ffprobe from settings: {custom_path}")
        return custom_path
    # Try to auto-detect from ffmpeg path
    ffmpeg_path = _normalize_path(settings.get("ffmpeg_path", ""))
    if ffmpeg_path:
        ffprobe_path = Path(ffmpeg_path).parent / get_exe_name("ffprobe")
        if ffprobe_path.exists():
            _logger.debug(f"Using ffprobe auto-detected: {ffprobe_path}")
            return str(ffprobe_path)
    # Try bundled locations beside exe / onefile extraction / source root
    for cand in _candidate_paths(get_exe_name("ffprobe")):
        if cand.exists():
            _logger.debug(f"Using ffprobe bundled: {cand}")
            return str(cand)

    _logger.debug(f"Using ffprobe from system PATH (settings file: {SETTINGS_FILE}, exists: {SETTINGS_FILE.exists()})")
    return "ffprobe"  # Use system PATH


def _win_no_window_kwargs():
    """Return kwargs to hide console window on Windows"""
    import os
    if os.name == "nt":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def _get_ffmpeg_cmd_timeout_sec() -> float:
    try:
        return max(1.0, float(os.getenv("APP_FFMPEG_CMD_TIMEOUT_SEC", "3600")))
    except Exception:
        return 3600.0


def _get_ffmpeg_tail_lines() -> int:
    try:
        return max(20, min(2000, int(os.getenv("APP_FFMPEG_CMD_TAIL_LINES", "200"))))
    except Exception:
        return 200


def _get_ffmpeg_log_line_limit() -> int:
    try:
        return max(0, min(2000, int(os.getenv("APP_FFMPEG_CMD_LOG_LINES", "200"))))
    except Exception:
        return 200


def _kill_process_tree(proc: subprocess.Popen) -> None:
    try:
        if proc.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **_win_no_window_kwargs(),
            )
            return
        os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _reader_thread(stream, tail, state, log_func, log_limit: int) -> None:
    try:
        for line in iter(stream.readline, ""):
            text = (line or "").rstrip("\r\n")
            if not text:
                continue
            tail.append(text)
            state["line_count"] = state.get("line_count", 0) + 1
            if not log_func:
                continue
            if state["line_count"] <= log_limit:
                log_func(f"[ffmpeg] {text}")
            elif state["line_count"] == log_limit + 1:
                log_func(
                    f"[ffmpeg] output truncated after {log_limit} lines; "
                    "tail is retained in run_cmd output"
                )
    except Exception as exc:
        state["reader_error"] = str(exc)


def _is_truthy_env(name: str, default: str = "0") -> bool:
    val = os.getenv(name, default).strip().lower()
    return val not in {"0", "false", "no", "off"}


def _should_enable_hwaccel(cmd: list) -> bool:
    if not _is_truthy_env("APP_ENABLE_HWACCEL_DECODE", "0"):
        return False
    if not isinstance(cmd, list) or len(cmd) < 4:
        return False

    lower = [str(x).strip().lower() for x in cmd]
    if "-hwaccel" in lower:
        return False

    has_nvenc = False
    for idx, tok in enumerate(lower[:-1]):
        if tok in {"-c:v", "-codec:v", "-vcodec"} and lower[idx + 1] in _NVENC_ENCODERS:
            has_nvenc = True
            break
    if not has_nvenc:
        return False

    for idx, tok in enumerate(lower[:-1]):
        if tok != "-i":
            continue
        src = lower[idx + 1]
        if src.startswith(("lavfi", "concat:", "pipe:", "-")):
            return False
        return src.endswith(_VIDEO_EXTS)
    return False


def _inject_hwaccel(cmd: list, log_func=None) -> list:
    if not _should_enable_hwaccel(cmd):
        return cmd

    lower = [str(x).strip().lower() for x in cmd]
    try:
        first_i = lower.index("-i")
    except ValueError:
        return cmd

    patched = list(cmd[:first_i]) + ["-hwaccel", "cuda", "-hwaccel_device", "0"] + list(cmd[first_i:])
    if log_func:
        log_func("[ffmpeg] hwaccel decode enabled: cuda")
    return patched


def run_cmd(cmd: list, log_func=None, cwd=None, cancel_check=None) -> Tuple[bool, str]:
    """Run subprocess with a hard timeout and bounded output tail.

    `cancel_check` is an optional callable returning True to abort early
    (the ffmpeg process tree is SIGKILLed cleanly).
    """
    try:
        cmd_to_run = _inject_hwaccel(cmd, log_func=log_func)
        timeout_sec = _get_ffmpeg_cmd_timeout_sec()
        tail = deque(maxlen=_get_ffmpeg_tail_lines())
        state = {"line_count": 0}
        popen_kwargs = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "cwd": str(cwd) if cwd else None,
            "encoding": "utf-8",
            # Critical for M6: without start_new_session=True on Linux,
            # killpg(proc.pid, ...) targets the child PID (not a process
            # group leader) and is undefined behaviour — leaks the ffmpeg
            # process when the parent process is killed. start_new_session
            # makes the child its own session+pg leader so we can kill the
            # whole tree cleanly.
            "start_new_session": True,
            "errors": "ignore",
            **_win_no_window_kwargs(),
        }
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True

        label = " ".join(str(x) for x in cmd_to_run[:4])
        with acquire_ffmpeg_slot(label=label, log_func=log_func):
            started = time.monotonic()
            p = subprocess.Popen(
                cmd_to_run,
                **popen_kwargs,
            )
            reader = threading.Thread(
                target=_reader_thread,
                args=(p.stdout, tail, state, log_func, _get_ffmpeg_log_line_limit()),
                daemon=True,
            )
            reader.start()
            timed_out = False
            cancelled_early = False
            try:
                # Poll in small slices so we can react to cancel quickly
                slice_sec = 0.5
                elapsed = 0.0
                while True:
                    try:
                        return_code = p.wait(timeout=slice_sec)
                        break
                    except subprocess.TimeoutExpired:
                        elapsed += slice_sec
                        if cancel_check and cancel_check():
                            cancelled_early = True
                            _kill_process_tree(p)
                            return_code = p.wait(timeout=10)
                            break
                        if elapsed >= timeout_sec:
                            timed_out = True
                            _kill_process_tree(p)
                            return_code = p.wait(timeout=10)
                            break
            finally:
                if p.stdout:
                    try:
                        p.stdout.close()
                    except Exception:
                        pass
                reader.join(timeout=2)

        elapsed = time.monotonic() - started
        out = "\n".join(tail)
        prefix = (
            f"run_cmd timeout after {timeout_sec:.1f}s; killed process tree; "
            f"elapsed={elapsed:.1f}s; lines={state.get('line_count', 0)}"
            if timed_out
            else f"run_cmd completed; elapsed={elapsed:.1f}s; lines={state.get('line_count', 0)}"
        )
        if state.get("reader_error"):
            prefix += f"; reader_error={state['reader_error']}"
        if timed_out and log_func:
            log_func(f"[ERROR] {prefix}")
        if cancelled_early and log_func:
            log_func(f"[ffmpeg] cancelled by job; killed process tree")
        if state.get("line_count", 0) > len(tail):
            out = (
                f"{prefix}\n"
                f"[ffmpeg] output truncated to last {len(tail)} lines "
                f"from {state.get('line_count', 0)} total lines\n"
                f"{out}"
            )
        elif timed_out:
            out = f"{prefix}\n{out}".strip()
        return (return_code == 0 and not timed_out and not cancelled_early, out)
    except FileNotFoundError as e:
        msg = f"ffmpeg/ffprobe not found: {e}"
        if log_func:
            log_func(f"[ERROR] {msg}")
        return (False, msg)
    except Exception as e:
        if log_func:
            log_func(f"[ERROR] run_cmd fail: {e}")
        return (False, str(e))


def ffprobe_json(path: Path) -> dict:
    """Get video metadata using ffprobe"""
    cmd = [
        get_ffprobe_path(),
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path)
    ]

    ok, out = run_cmd(cmd)
    if ok:
        try:
            return json.loads(out)
        except:
            pass
    return {}


def get_video_info(path: Path) -> VideoInfo:
    """Get video information including audio stream detection"""
    data = ffprobe_json(path)

    info = VideoInfo()

    # Get video and audio streams
    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type", "")

        if codec_type == "video":
            info.width = stream.get("width", 0)
            info.height = stream.get("height", 0)

            # FPS
            fps_str = stream.get("r_frame_rate", "25/1")
            try:
                num, den = map(int, fps_str.split("/"))
                info.fps = num / den if den > 0 else 25.0
            except:
                info.fps = 25.0

        elif codec_type == "audio":
            info.has_audio = True
            info.audio_codec = stream.get("codec_name")

    # Duration
    fmt = data.get("format", {})
    try:
        info.duration = float(fmt.get("duration", 0))
    except:
        info.duration = 0.0

    return info


def has_audio_stream(path: Path) -> bool:
    """Quick check if file has audio stream"""
    info = get_video_info(path)
    return info.has_audio

