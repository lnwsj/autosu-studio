"""Normalize engine — ffmpeg filter chain builders + loudnorm pass1.

Builds:
- scale + aspect ratio filter (``_scale_filter_for``)
- video + audio filter chain (``_build_filter_complex``)
- 2-pass loudnorm pass1 analysis (``_run_loudnorm_pass1``)
"""
from __future__ import annotations

import json
import re
import subprocess
from typing import Any

from .settings import NormalizeSettings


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

    # Color
    if s.auto_color:
        vf.append("eq=contrast=1.05:brightness=0.02:saturation=1.05")
        vf.append("curves=preset=lighter")
    elif s.brightness != 0.0 or s.contrast != 1.0 or s.saturation != 1.0:
        vf.append(
            f"eq=brightness={s.brightness:.3f}:contrast={s.contrast:.3f}:saturation={s.saturation:.3f}"
        )

    # Scale + aspect
    sc = _scale_filter_for(s.target_resolution, s.target_aspect)
    if sc:
        vf.append(sc)

    # FPS
    if s.target_fps:
        vf.append(f"fps={s.target_fps}")

    # Format yuv420p (compatibility)
    if vf:
        vf.append("format=yuv420p")

    # Silence removal (BEFORE loudness so we cut gaps, then normalize remaining audio)
    if has_audio and s.remove_silence:
        af.append(
            f"silenceremove="
            f"start_periods=0:stop_periods=-1:"
            f"start_threshold={s.silence_threshold_db}dB:"
            f"stop_threshold={s.silence_threshold_db}dB:"
            f"start_silence={s.silence_min_duration_sec}:"
            f"stop_silence={s.silence_min_duration_sec}:"
            f"leave_silence=0"
        )

    # Audio loudness
    if has_audio and s.audio_lufs is not None:
        af.append(f"loudnorm=I={s.audio_lufs}:TP=-1.5:LRA=11")

    # Audio resample / channel mix
    if has_audio:
        if s.audio_channels:
            if s.audio_channels == 1:
                af.append("pan=mono|c0=c0")
            else:
                af.append("pan=stereo|c0=c0|c1=c1")
        if s.audio_sample_rate:
            af.append(f"aresample={s.audio_sample_rate}")

    return vf, af


def _run(cmd: list[str], log: Any = None) -> tuple[int, str, str]:
    """Run subprocess, capture stdout+stderr, return (rc, stdout, stderr)."""
    if log is None:
        log = lambda m: print(f"[normalize] {m}", flush=True)
    log(f"$ {' '.join(cmd[:6])}...")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60 * 30)
    return proc.returncode, proc.stdout, proc.stderr


def _run_loudnorm_pass1(
    input_path: str | Path,
    target_lufs: float,
    log: Any = None,
    ffmpeg_path: str | None = None,
) -> dict[str, float]:
    """First pass: analyze audio loudness, return measured_* values."""
    from .probe import get_ffmpeg_path
    ffmpeg = ffmpeg_path or get_ffmpeg_path()
    cmd = [
        ffmpeg, "-hide_banner", "-nostats",
        "-i", str(input_path),
        "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    rc, so, se = _run(cmd, log)
    try:
        m = re.search(r"\{[^{}]*\"input_i\".*\}", se, re.DOTALL)
        if m:
            return json.loads(m.group(0))
    except Exception:
        pass
    return {}


def detect_silence_ranges(
    input_path: str | Path,
    threshold_db: float = -30.0,
    min_duration_sec: float = 0.3,
    log: Any = None,
    ffmpeg_path: str | None = None,
) -> list[tuple[float, float | None]]:
    """Run ffmpeg silencedetect, return list of (start_sec, end_sec_or_None) silence ranges.

    End is None for trailing silence (silence goes to end of file).
    """
    if log is None:
        log = lambda m: print(f"[normalize] {m}", flush=True)
    from .probe import get_ffmpeg_path
    ffmpeg = ffmpeg_path or get_ffmpeg_path()
    cmd = [
        ffmpeg, "-hide_banner", "-i", str(input_path),
        "-af", f"silencedetect=noise={threshold_db}dB:d={min_duration_sec}",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    text = proc.stderr
    starts = [float(m.group(1)) for m in re.finditer(r"silence_start: ([\d.]+)", text)]
    ends = [float(m.group(1)) for m in re.finditer(r"silence_end: ([\d.]+)", text)]
    ranges: list[tuple[float, float | None]] = []
    for i, s in enumerate(starts):
        if i < len(ends):
            ranges.append((s, ends[i]))
        else:
            ranges.append((s, None))
    log(f"detected {len(ranges)} silence range(s): {ranges[:5]}{'...' if len(ranges) > 5 else ''}")
    return ranges


def build_silence_remove_filter(
    silence_ranges: list[tuple[float, float | None]],
    total_duration: float,
    padding_sec: float = 0.05,
) -> str | None:
    """Build ffmpeg trim+concat filter that removes silence from BOTH video and audio.

    Returns the filter_complex string, or None if no KEEP ranges.
    Output labels: [outv] and [outa].
    """
    # Invert silence ranges to get KEEP ranges
    keep_ranges: list[tuple[float, float]] = []
    prev_end = 0.0
    for s, e in silence_ranges:
        ks = prev_end + padding_sec
        ke = (s - padding_sec) if e is not None else total_duration
        if ke - ks > 0.05:  # Only keep if meaningful length
            keep_ranges.append((ks, ke))
        prev_end = e if e is not None else total_duration
    if prev_end < total_duration - padding_sec:
        keep_ranges.append((prev_end + padding_sec, total_duration))

    if not keep_ranges:
        return None

    n = len(keep_ranges)
    v_filters = [
        f"[0:v]trim=start={s}:end={e},setpts=PTS-STARTPTS[v{i}]"
        for i, (s, e) in enumerate(keep_ranges)
    ]
    a_filters = [
        f"[0:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS[a{i}]"
        for i, (s, e) in enumerate(keep_ranges)
    ]
    if n == 1:
        v_concat = "[v0]null[outv]"
        a_concat = "[a0]anull[outa]"
    else:
        v_inputs = "".join(f"[v{i}]" for i in range(n))
        a_inputs = "".join(f"[a{i}]" for i in range(n))
        v_concat = f"{v_inputs}concat=n={n}:v=1:a=0[outv]"
        a_concat = f"{a_inputs}concat=n={n}:v=0:a=1[outa]"

    return ";".join(v_filters + a_filters + [v_concat, a_concat])
