"""Normalize engine — video probe + ffmpeg path resolution."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


def _log(m: str) -> None:
    print(f"[normalize] {m}", flush=True)


def get_ffmpeg_path() -> str:
    return os.getenv("AUTOSU_FFMPEG_PATH", "ffmpeg")


def get_ffprobe_path() -> str:
    ff = get_ffmpeg_path()
    # ffmpeg + ffprobe in same dir typically
    if "/" in ff:
        return str(Path(ff).parent / "ffprobe")
    return "ffprobe"


# ---------------------------------------------------------------------------
# Probe (for preview / validate input)
# ---------------------------------------------------------------------------
@dataclass
class VideoProbe:
    duration_sec: float
    width: int
    height: int
    fps: float
    video_codec: str
    audio_codec: str
    audio_sample_rate: int
    audio_channels: int
    bitrate: int
    size_bytes: int


def probe_video(path: str | Path) -> VideoProbe:
    """Read stream metadata via ffprobe."""
    ffprobe = get_ffprobe_path()
    if not shutil.which(ffprobe) and not Path(ffprobe).exists():
        raise RuntimeError(f"ffprobe not found at {ffprobe}")
    cmd = [
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {out.stderr[:500]}")
    data = json.loads(out.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    rfr = v.get("r_frame_rate", "0/1")
    try:
        num, den = rfr.split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except Exception:
        fps = 0.0
    return VideoProbe(
        duration_sec=float(fmt.get("duration", 0) or 0),
        width=int(v.get("width", 0) or 0),
        height=int(v.get("height", 0) or 0),
        fps=round(fps, 3),
        video_codec=str(v.get("codec_name", "")),
        audio_codec=str(v.get("codec_name", "")),
        audio_sample_rate=int(a.get("sample_rate", 0) or 0),
        audio_channels=int(a.get("channels", 0) or 0),
        bitrate=int(fmt.get("bit_rate", 0) or 0),
        size_bytes=int(fmt.get("size", 0) or 0),
    )
