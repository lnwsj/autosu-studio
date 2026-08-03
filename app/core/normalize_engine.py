"""Normalize video engine — ffmpeg-based pipeline for cleaning/standardizing videos.

Pipeline:
  1. (Optional) Trim cut at start/end
  2. (Optional) Audio loudness normalize (EBU R128, 2-pass)
  3. (Optional) Audio resample + channel mix
  4. (Optional) Color: auto or manual
  5. (Optional) Video scale (resolution + aspect)
  6. (Optional) Video FPS
  7. Encode with libx264 / h264_nvenc / libx265

Outputs:
  - Normalized MP4
  - Sidecar JSON with loudness measurements
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .normalize_settings import NormalizeSettings


_LOG = None
def _log(m: str) -> None:
    print(f"[normalize] {m}", flush=True)


def get_ffmpeg_path() -> str:
    import os
    return os.getenv("AUTOSU_FFMPEG_PATH", "ffmpeg")


def get_ffprobe_path() -> str:
    import os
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
    # FPS from r_frame_rate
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
        audio_codec=str(a.get("codec_name", "")),
        audio_sample_rate=int(a.get("sample_rate", 0) or 0),
        audio_channels=int(a.get("channels", 0) or 0),
        bitrate=int(fmt.get("bit_rate", 0) or 0),
        size_bytes=int(fmt.get("size", 0) or 0),
    )


# ---------------------------------------------------------------------------
# Build ffmpeg command
# ---------------------------------------------------------------------------
def _scale_filter_for(resolution: str | None, aspect: str | None) -> str:
    """Build vf scale + setsar expression."""
    parts: list[str] = []
    if resolution == "480p":
        parts.append("scale=-2:480")
    elif resolution == "720p":
        parts.append("scale=-2:720")
    elif resolution == "1080p":
        parts.append("scale=-2:1080")
    elif resolution == "4k" or resolution == "2160p":
        parts.append("scale=-2:2160")
    # aspect ratio pad if requested
    if aspect == "16:9":
        parts.append("pad=ceil(iw/2)*2:ceil(ih/16*9)*2:(ow-iw)/2:(oh-ih)/2:color=black")
    elif aspect == "9:16":
        parts.append("pad=ceil(iw/9*16)*2:ceil(ih/2)*2:(ow-iw)/2:(oh-ih)/2:color=black")
    elif aspect == "1:1":
        parts.append("pad=(ih)*1:(ih):(ow-iw)/2:0:color=black")
    elif aspect == "4:3":
        parts.append("pad=ceil(iw/4*3)*2:ceil(ih/2)*2:(ow-iw)/2:(oh-ih)/2:color=black")
    if parts:
        return ",".join(parts)
    return ""


def _build_filter_complex(
    s: NormalizeSettings,
    has_audio: bool,
) -> tuple[list[str], list[str]]:
    """Build (vf, af) filter chains. Both may be empty list (= no filter)."""
    vf: list[str] = []
    af: list[str] = []

    # ---- Trim (via -ss / -t) — handled outside, NOT in filter, so exact cut
    # Skip in filter

    # ---- Color ----
    if s.auto_color:
        vf.append("eq=contrast=1.05:brightness=0.02:saturation=1.05")
        vf.append("curves=preset=lighter")
    elif s.brightness != 0.0 or s.contrast != 1.0 or s.saturation != 1.0:
        vf.append(
            f"eq=brightness={s.brightness:.3f}:contrast={s.contrast:.3f}:saturation={s.saturation:.3f}"
        )

    # ---- Scale + aspect ----
    sc = _scale_filter_for(s.target_resolution, s.target_aspect)
    if sc:
        vf.append(sc)

    # ---- FPS ----
    if s.target_fps:
        vf.append(f"fps={s.target_fps}")

    # ---- Format yuv420p (compatibility) ----
    if vf:
        vf.append("format=yuv420p")

    # ---- Audio loudness ----
    if has_audio and s.audio_lufs is not None:
        af.append(
            f"loudnorm=I={s.audio_lufs}:TP=-1.5:LRA=11"
        )

    # ---- Audio resample / channel mix ----
    if has_audio:
        if s.audio_channels:
            if s.audio_channels == 1:
                af.append("pan=mono|c0=c0")
            else:
                af.append(f"pan=stereo|c0=c0|c1=c1")
        if s.audio_sample_rate:
            af.append(f"aresample={s.audio_sample_rate}")

    return vf, af


def _run(cmd: list[str], log: Any = None) -> tuple[int, str, str]:
    """Run subprocess, capture stdout+stderr, return (rc, stdout, stderr)."""
    log = log or _log
    log(f"$ {' '.join(cmd[:6])}...")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60 * 30)
    return proc.returncode, proc.stdout, proc.stderr


# ---------------------------------------------------------------------------
# 2-pass loudnorm (analysis + apply)
# ---------------------------------------------------------------------------
def _run_loudnorm_pass1(
    input_path: str | Path,
    target_lufs: float,
    log: Any = None,
) -> dict[str, float]:
    """First pass: analyze audio loudness, return measured_* values."""
    ffmpeg = get_ffmpeg_path()
    cmd = [
        ffmpeg, "-hide_banner", "-nostats",
        "-i", str(input_path),
        "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    rc, so, se = _run(cmd, log)
    # Parse JSON from stderr (ffmpeg prints it at the end)
    try:
        # Find the JSON block in stderr
        m = re.search(r"\{[^{}]*\"input_i\".*\}", se, re.DOTALL)
        if m:
            return json.loads(m.group(0))
    except Exception:
        pass
    # Fallback — no measurement
    return {}


# ---------------------------------------------------------------------------
# Main: normalize one file
# ---------------------------------------------------------------------------
def run_normalize(
    *,
    input_path: str | Path,
    output_path: str | Path,
    settings: NormalizeSettings,
    log: Any = None,
    ffmpeg_path: str | None = None,
) -> dict[str, Any]:
    """Run the full normalize pipeline. Returns result dict.

    Result:
      {
        "ok": bool,
        "input_path": str,
        "output_path": str,
        "duration_sec": float,
        "size_in_bytes": int,
        "size_out_bytes": int,
        "ffmpeg_rc": int,
        "measurements": {...},  # loudnorm pass1 output
        "error": str,
      }
    """
    log = log or _log
    ffmpeg = ffmpeg_path or get_ffmpeg_path()
    input_path = str(input_path)
    output_path = str(output_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # Probe input
    try:
        probe = probe_video(input_path)
    except Exception as e:
        return {"ok": False, "error": f"probe failed: {e}"}

    has_audio = bool(probe.audio_codec)

    # Build filter
    vf, af = _build_filter_complex(settings, has_audio)

    # 2-pass loudnorm if needed
    measurements: dict[str, float] = {}
    if has_audio and settings.audio_lufs is not None:
        log(f"loudnorm pass1: target={settings.audio_lufs} LUFS")
        measurements = _run_loudnorm_pass1(input_path, settings.audio_lufs, log)
        if measurements:
            # Rebuild audio filter with measured values for accurate 2nd pass
            ln_filter = (
                f"loudnorm=I={settings.audio_lufs}:TP=-1.5:LRA=11"
                f":measured_I={measurements.get('input_i', -23)}"
                f":measured_TP={measurements.get('input_tp', -2)}"
                f":measured_LRA={measurements.get('input_lra', 7)}"
                f":measured_thresh={measurements.get('input_thresh', -34)}"
                f":offset={measurements.get('target_offset', 0)}"
                f":linear=true:print_format=summary"
            )
            af = [ln_filter]
            # Re-append resample/pan if requested
            if settings.audio_channels:
                af.append("pan=stereo|c0=c0|c1=c1" if settings.audio_channels == 2 else "pan=mono|c0=c0")
            if settings.audio_sample_rate:
                af.append(f"aresample={settings.audio_sample_rate}")

    # Build final ffmpeg command
    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-nostats"]
    # Trim
    if settings.trim_start_sec > 0:
        cmd.extend(["-ss", str(settings.trim_start_sec)])
    if settings.trim_end_sec is not None:
        duration = settings.trim_end_sec - settings.trim_start_sec
        cmd.extend(["-t", str(max(0, duration))])
    cmd.extend(["-i", input_path])

    if vf:
        cmd.extend(["-vf", ",".join(vf)])
    if af:
        cmd.extend(["-af", ",".join(af)])

    # Codec
    codec = settings.video_codec
    if codec == "h264_nvenc":
        cmd.extend(["-c:v", "h264_nvenc", "-preset", settings.video_preset, "-rc", "vbr", "-cq", str(settings.video_crf)])
    elif codec == "libx265":
        cmd.extend(["-c:v", "libx265", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])

    # Audio
    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", settings.audio_bitrate])
    # Faststart for web
    cmd.extend(["-movflags", "+faststart"])
    cmd.append(output_path)

    log(f"running ffmpeg normalize (codec={codec}, vf={len(vf)} filters, af={len(af)} filters)")
    rc, so, se = _run(cmd, log)
    if rc != 0:
        log(f"ffmpeg failed: rc={rc} stderr_tail={se[-300:]}")
        return {
            "ok": False,
            "input_path": input_path,
            "output_path": output_path,
            "ffmpeg_rc": rc,
            "error": (se or so)[-1000:],
            "measurements": measurements,
        }

    size_out = Path(output_path).stat().st_size if Path(output_path).exists() else 0
    return {
        "ok": True,
        "input_path": input_path,
        "output_path": output_path,
        "duration_sec": probe.duration_sec,
        "size_in_bytes": probe.size_bytes,
        "size_out_bytes": size_out,
        "ffmpeg_rc": rc,
        "measurements": measurements,
        "error": "",
    }


__all__ = [
    "VideoProbe",
    "probe_video",
    "run_normalize",
    "get_ffmpeg_path",
    "get_ffprobe_path",
]
