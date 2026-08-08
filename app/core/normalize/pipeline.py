"""Normalize engine — main pipeline: run_normalize().

Orchestrates: probe → build filter chain → 2-pass loudnorm → ffmpeg encode.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .filters import _build_filter_complex, _run, _run_loudnorm_pass1
from .probe import get_ffmpeg_path, probe_video
from .settings import NormalizeSettings


def _log(m: str) -> None:
    print(f"[normalize] {m}", flush=True)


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
    vf, af = _build_filter_complex(settings, has_audio)

    # 2-pass loudnorm if needed
    measurements: dict[str, float] = {}
    if has_audio and settings.audio_lufs is not None:
        log(f"loudnorm pass1: target={settings.audio_lufs} LUFS")
        measurements = _run_loudnorm_pass1(input_path, settings.audio_lufs, log, ffmpeg)
        if measurements:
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
            if settings.audio_channels:
                af.append("pan=stereo|c0=c0|c1=c1" if settings.audio_channels == 2 else "pan=mono|c0=c0")
            if settings.audio_sample_rate:
                af.append(f"aresample={settings.audio_sample_rate}")

    # Build final ffmpeg command
    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-nostats"]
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

    codec = settings.video_codec
    if codec == "h264_nvenc":
        cmd.extend(["-c:v", "h264_nvenc", "-preset", settings.video_preset, "-rc", "vbr", "-cq", str(settings.video_crf)])
    elif codec == "libx265":
        cmd.extend(["-c:v", "libx265", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])

    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", settings.audio_bitrate])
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
