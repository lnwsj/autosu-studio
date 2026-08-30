"""ffprobe wrapper — duration, codec, audio track detection."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class ProbeResult:
    duration_sec: float = 0.0
    width: int = 0
    height: int = 0
    has_audio: bool = False
    video_codec: str = ""
    audio_codec: str = ""
    bitrate_kbps: int = 0


def resolve_ffmpeg(override: str = "") -> str:
    if override and Path(override).exists():
        return override
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        "ffmpeg not found on PATH. Install ffmpeg or set CLIPFORGE_FFMPEG_PATH."
    )


def resolve_ffprobe(override: str = "", ffmpeg_path: str = "") -> str:
    if override and Path(override).exists():
        return override
    found = shutil.which("ffprobe")
    if found:
        return found
    # ffprobe usually lives next to ffmpeg
    ffmpeg_dir = Path(ffmpeg_path).parent if ffmpeg_path else Path(".")
    candidate = ffmpeg_dir / ("ffprobe.exe" if ffmpeg_path.endswith(".exe") else "ffprobe")
    if candidate.exists():
        return str(candidate)
    raise FileNotFoundError("ffprobe not found.")


def probe(video_path: str, ffmpeg_path: str = "", ffprobe_path: str = "") -> ProbeResult:
    """Return metadata for a video file using ffprobe."""
    if not ffprobe_path:
        ffprobe_path = resolve_ffprobe(ffprobe_path, ffmpeg_path)
    if not ffmpeg_path:
        ffmpeg_path = resolve_ffmpeg(ffmpeg_path)

    cmd = [
        ffprobe_path,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        video_path,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {out.stderr.strip()}")

    data = json.loads(out.stdout)
    fmt = data.get("format", {})
    duration = float(fmt.get("duration", 0.0) or 0.0)
    bitrate = int(fmt.get("bit_rate", 0) or 0) // 1000

    result = ProbeResult(
        duration_sec=duration,
        bitrate_kbps=bitrate,
    )

    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and not result.video_codec:
            result.video_codec = stream.get("codec_name", "")
            result.width = int(stream.get("width", 0) or 0)
            result.height = int(stream.get("height", 0) or 0)
        elif stream.get("codec_type") == "audio":
            result.has_audio = True
            result.audio_codec = stream.get("codec_name", "")

    return result
