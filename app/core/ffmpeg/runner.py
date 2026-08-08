"""FFmpeg subprocess runner + ffprobe metadata.

Public API: ``run_cmd``, ``ffprobe_json``, ``get_video_info``, ``has_audio_stream``.
Internals: ``_kill_process_tree``, ``_reader_thread``, hwaccel helpers.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Tuple

from .._compat import VideoInfo
from ..ffmpeg_guard import acquire_ffmpeg_slot
from .paths import get_ffprobe_path


# NVENC encoders that benefit from CUDA hwaccel decode
_NVENC_ENCODERS = {"h264_nvenc", "hevc_nvenc", "av1_nvenc"}
_VIDEO_EXTS = (
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".mts", ".flv", ".wmv"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _win_no_window_kwargs():
    """Return kwargs to hide console window on Windows."""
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
                log_func(f"[ffmpeg] output truncated after {log_limit} lines; tail retained")
    except Exception as exc:
        state["reader_error"] = str(exc)


def _is_truthy_env(name: str, default: str = "0") -> bool:
    val = os.getenv(name, default).strip().lower()
    return val not in {"0", "false", "no", "off"}


def _should_enable_hwaccel(cmd: list) -> bool:
    if not _is_truthy_env("APP_ENABLE_HWACCEL_DECODE", "0") or not isinstance(cmd, list) or len(cmd) < 4:
        return False
    lower = [str(x).strip().lower() for x in cmd]
    if "-hwaccel" in lower:
        return False
    has_nvenc = any(
        lower[i] in {"-c:v", "-codec:v", "-vcodec"} and lower[i + 1] in _NVENC_ENCODERS
        for i in range(len(lower) - 1)
    )
    if not has_nvenc:
        return False
    for i, tok in enumerate(lower[:-1]):
        if tok == "-i":
            src = lower[i + 1]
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


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def run_cmd(cmd: list, log_func=None, cwd=None, cancel_check=None) -> Tuple[bool, str]:
    """Run subprocess with hard timeout, cancel, and bounded output tail.

    `cancel_check` returning True aborts early (SIGKILL the process tree).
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
            "errors": "ignore",
            **_win_no_window_kwargs(),
        }
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True

        label = " ".join(str(x) for x in cmd_to_run[:4])
        with acquire_ffmpeg_slot(label=label, log_func=log_func):
            started = time.monotonic()
            p = subprocess.Popen(cmd_to_run, **popen_kwargs)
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
    cmd = [get_ffprobe_path(), "-v", "quiet", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    ok, out = run_cmd(cmd)
    if ok:
        try:
            return json.loads(out)
        except Exception:
            pass
    return {}


def _safe_float(v, default=0.0) -> float:
    try:
        return float(v or 0)
    except (ValueError, TypeError):
        return default


def _safe_int(v, default=0) -> int:
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return default


def get_video_info(path: Path) -> VideoInfo:
    """Get video information including audio stream detection"""
    data = ffprobe_json(path)
    info = VideoInfo()
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            info.width = _safe_int(stream.get("width"))
            info.height = _safe_int(stream.get("height"))
            info.codec = stream.get("codec_name", "")
            fps_str = stream.get("r_frame_rate", "0/1")
            try:
                num, den = fps_str.split("/")
                info.fps = float(num) / float(den) if float(den) != 0 else 0.0
            except Exception:
                info.fps = 0.0
            info.pix_fmt = stream.get("pix_fmt", "")
        elif stream.get("codec_type") == "audio":
            info.has_audio = True
            info.audio_codec = stream.get("codec_name", "")
            info.sample_rate = _safe_int(stream.get("sample_rate"))
    fmt = data.get("format", {})
    info.duration = _safe_float(fmt.get("duration"))
    info.bit_rate = _safe_int(fmt.get("bit_rate"))
    return info


def has_audio_stream(path: Path) -> bool:
    """Quick boolean check for audio stream presence."""
    return get_video_info(path).has_audio
