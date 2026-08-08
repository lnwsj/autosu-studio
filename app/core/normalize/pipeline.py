"""Normalize engine — main pipeline: run_normalize().

Orchestrates: probe → build filter chain → 2-pass loudnorm → ffmpeg encode.
Supports auto silence removal (2-pass: detect then trim+concat both video+audio).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .filters import (
    _build_filter_complex,
    _run,
    _run_loudnorm_pass1,
    build_silence_remove_filter,
    detect_silence_ranges,
)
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
        "measurements": {...},
        "silence_ranges": [...],   # only when remove_silence=True
        "silence_removed_sec": float,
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

    # === SILENCE REMOVAL: 2-pass approach ===
    # Pass 1: detect silence ranges
    # Pass 2: build filter that trims BOTH video and audio
    silence_ranges: list[tuple[float, float | None]] = []
    silence_filter_complex: str | None = None
    if has_audio and settings.remove_silence:
        log(
            f"silence remove pass1: detect (threshold={settings.silence_threshold_db}dB, "
            f"min_dur={settings.silence_min_duration_sec}s)"
        )
        silence_ranges = detect_silence_ranges(
            input_path,
            threshold_db=settings.silence_threshold_db,
            min_duration_sec=settings.silence_min_duration_sec,
            log=log,
            ffmpeg_path=ffmpeg,
        )
        if silence_ranges:
            silence_filter_complex = build_silence_remove_filter(
                silence_ranges,
                total_duration=probe.duration_sec,
                padding_sec=settings.silence_padding_sec,
            )

    # If silence filter is built, we use ONLY that (skip vf/af chains)
    # Otherwise, use the standard normalize filter chain
    if silence_filter_complex:
        filter_complex = silence_filter_complex
        output_labels_v = "[outv]"
        output_labels_a = "[outa]" if has_audio else None
    else:
        # Standard path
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
                af = [ln_filter] + af[1:] if af else [ln_filter]

        # Build a simple filter_complex if needed
        if vf or af:
            parts = []
            if vf:
                parts.append(f"[0:v]{','.join(vf)}[outv]")
            if af and has_audio:
                parts.append(f"[0:a]{','.join(af)}[outa]")
            filter_complex = ";".join(parts)
            output_labels_v = "[outv]" if vf else None
            output_labels_a = "[outa]" if (af and has_audio) else None
        else:
            filter_complex = None
            output_labels_v = None
            output_labels_a = None

    # Build final ffmpeg command
    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-nostats"]
    if settings.trim_start_sec > 0 and not silence_filter_complex:
        cmd.extend(["-ss", str(settings.trim_start_sec)])
    if settings.trim_end_sec is not None and not silence_filter_complex:
        duration = settings.trim_end_sec - settings.trim_start_sec
        cmd.extend(["-t", str(max(0, duration))])
    cmd.extend(["-i", input_path])

    if filter_complex:
        cmd.extend(["-filter_complex", filter_complex])

    codec = settings.video_codec
    if codec == "h264_nvenc":
        cmd.extend(["-c:v", "h264_nvenc", "-preset", settings.video_preset, "-rc", "vbr", "-cq", str(settings.video_crf)])
    elif codec == "libx265":
        cmd.extend(["-c:v", "libx265", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", settings.video_preset, "-crf", str(settings.video_crf)])

    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", settings.audio_bitrate])

    # Map outputs
    if output_labels_v:
        cmd.extend(["-map", output_labels_v])
    else:
        cmd.extend(["-map", "0:v"])
    if output_labels_a:
        cmd.extend(["-map", output_labels_a])
    elif has_audio:
        cmd.extend(["-map", "0:a"])

    cmd.extend(["-movflags", "+faststart"])
    cmd.append(output_path)

    log(f"running ffmpeg normalize (codec={codec}, silence_remove={silence_filter_complex is not None})")
    rc, so, se = _run(cmd, log)
    if rc != 0:
        log(f"ffmpeg failed: rc={rc} stderr_tail={se[-300:]}")
        return {
            "ok": False,
            "input_path": input_path,
            "output_path": output_path,
            "ffmpeg_rc": rc,
            "error": (se or so)[-1000:],
        }

    # Calculate silence removed
    silence_removed_sec = 0.0
    if silence_ranges:
        for s, e in silence_ranges:
            dur = (e if e is not None else probe.duration_sec) - s
            silence_removed_sec += dur

    size_out = Path(output_path).stat().st_size if Path(output_path).exists() else 0
    return {
        "ok": True,
        "input_path": input_path,
        "output_path": output_path,
        "duration_sec": probe.duration_sec,
        "size_in_bytes": probe.size_bytes,
        "size_out_bytes": size_out,
        "ffmpeg_rc": rc,
        "silence_ranges": silence_ranges,
        "silence_removed_sec": silence_removed_sec,
        "error": "",
    }
