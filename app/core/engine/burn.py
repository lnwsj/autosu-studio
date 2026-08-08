"""AutoSu engine — SRT writing + ffmpeg subtitle burn pipeline.

Public:
- _write_srt — write cues to .srt file
- _ffprobe_video_size — read video dimensions
- _write_ass — write cues to .ass file (with template style)
- _subtitle_alignment — vertical position from settings
- _build_subtitles_filter — build the ffmpeg subtitles filter arg
- _run_ffmpeg_burn — execute the burn (with encoder fallback chain)
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import LogCallback, CancelCheck
from .encoder import _build_video_encode_args
from .karaoke import _is_ass_raw_text, _strip_ass_raw_prefix
from .srt_ass import (
    _ffmpeg_escape_filter_value,
    _ffmpeg_filter_path,
    _sec_to_ass,
    _to_ass_color,
)
from .templates import _subtitle_template_style


def _write_srt(cues: list[tuple[float, float, str]], srt_path: Path) -> None:
    """Write cues to a standard SRT file."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[str] = []
    for idx, (start, end, text) in enumerate(cues, start=1):
        h = int(start // 3600); m = int((start % 3600) // 60); s = int(start % 60)
        ms = int(round((start - int(start)) * 1000))
        s_s = f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
        h2 = int(end // 3600); m2 = int((end % 3600) // 60); s2 = int(end % 60)
        ms2 = int(round((end - int(end)) * 1000))
        e_s = f"{h2:02d}:{m2:02d}:{s2:02d},{ms2:03d}"
        rows.append(f"{idx}\n{s_s} --> {e_s}\n{text}\n")
    srt_path.write_text("\n".join(rows), encoding="utf-8")


def _ffprobe_video_size(path: Path) -> tuple[int, int]:
    """Read width × height of a video via ffprobe."""
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=s=x:p=0", str(path),
            ],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            w, h = out.stdout.strip().split("x")
            return int(w), int(h)
    except Exception:
        pass
    return 0, 0


def _write_ass(
    cues: list[tuple[float, float, str]],
    ass_path: Path,
    settings: AutoSuSettings,
    input_video: Path | None = None,
    head_y: list[int] | None = None,
) -> None:
    """Write cues to an ASS subtitle file (with template style)."""
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    style = _subtitle_template_style(settings, input_video=input_video)
    # Build ASS header
    width, height = 1080, 1920
    if input_video is not None:
        w, h = _ffprobe_video_size(input_video)
        if w > 0 and h > 0:
            width, height = w, h
    play_res_x = width
    play_res_y = height
    font_name = "Arial"
    fp = style.get("font_path") or ""
    if fp:
        font_name = Path(fp).stem or "Arial"
    font_size = max(18, min(160, int(style.get("font_size") or 56)))
    primary = _to_ass_color(str(style.get("font_color") or "#ffffff"), 0)
    outline = _to_ass_color(str(style.get("border_color") or "#000000"), 0)
    box_op = max(0, min(100, int(style.get("background_opacity") or 35)))
    back = _to_ass_color(str(style.get("background_color") or "#000000"), box_op)
    # Position
    position_percent = max(0, min(100, int(style.get("position_percent") or 85)))
    if position_percent <= 45:
        align = 8
        margin_v = int(round(18 + (position_percent / 45.0) * 240))
    elif position_percent >= 55:
        align = 2
        margin_v = int(round(18 + ((100 - position_percent) / 45.0) * 240))
    else:
        align = 5
        margin_v = 20
    bold = -1 if style.get("bold") else 0
    italic = -1 if style.get("italic") else 0
    border_style = 1
    outline_size = max(1, min(4, int(style.get("outline_size") or 2)))
    shadow_size = max(0, min(2, int(style.get("shadow_size") or 1)))
    header = (
        "[Script Info]\n"
        f"PlayResX: {play_res_x}\nPlayResY: {play_res_y}\n"
        "ScaledBorderAndShadow: yes\n"
        "ScriptType: v4.00+\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font_name},{font_size},{primary},&H000000FF,{outline},{back},"
        f"{bold},{italic},0,0,100,100,0,0,{border_style},{outline_size},{shadow_size},"
        f"{align},40,40,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for i, (start, end, text) in enumerate(cues):
        # Karaoke: extract the \kf-tagged text
        if _is_ass_raw_text(text):
            text = _strip_ass_raw_prefix(text)
        # Override MarginV per-cue if we have head position (Karaoke Mode)
        this_margin_v = margin_v
        if head_y is not None and i < len(head_y):
            this_margin_v = int(head_y[i])
        lines.append(
            f"Dialogue: 0,{_sec_to_ass(start)},{_sec_to_ass(end)},Default,,0,0,{this_margin_v},,{text}"
        )
    ass_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_subtitles_filter(srt_path: Path, settings: AutoSuSettings) -> str:
    """Build the ffmpeg ``-vf subtitles=...`` filter arg."""
    fp = _ffmpeg_filter_path(srt_path)
    return f"subtitles={_ffmpeg_escape_filter_value(fp)}"


def _run_ffmpeg_burn(
    input_video: Path,
    srt_path: Path,
    cues: list[tuple[float, float, str]],
    output_video: Path,
    settings: AutoSuSettings,
    *,
    initial_encoder: str,
    encoder_chain: list[str],
    log: LogCallback,
    cancel_check: CancelCheck,
) -> tuple[bool, str, str, bool, dict[str, Any]]:
    """Run the ffmpeg burn with encoder fallback chain.

    Returns (ok, error, used_encoder, fallback_used, template_info).
    """
    from ._common import get_ffmpeg_path
    ffmpeg_exe = get_ffmpeg_path()
    output_video.parent.mkdir(parents=True, exist_ok=True)
    template_info: dict[str, Any] = {
        "requested_template_id": str(getattr(settings, "subtitle_template_id", "default")),
        "resolved_template_id": "",
        "randomized": False,
        "random_seed": "",
    }
    last_err = ""
    for encoder in encoder_chain:
        if cancel_check():
            return False, "cancelled", "", False, template_info
        # Write ASS file with template style
        ass_path = output_video.with_suffix(".ass")
        head_y = None
        # Karaoke head detection (best-effort)
        from .head_detector import detect_head_positions
        if any(_is_ass_raw_text(t) for _, _, t in cues):
            try:
                head_y = [y for _, _, y in detect_head_positions(input_video, cues, log=log)]
            except Exception as exc:
                log(f"[AutoSu][WARN] karaoke head detect failed: {exc}")
                head_y = None
        try:
            _write_ass(cues, ass_path, settings, input_video=input_video, head_y=head_y)
        except Exception as exc:
            log(f"[AutoSu][WARN] _write_ass failed: {exc}")
        # Build the ffmpeg command
        vf = _build_subtitles_filter(ass_path, settings)
        encode_args = _build_video_encode_args(encoder)
        cmd: list[str] = [
            ffmpeg_exe, "-y", "-hide_banner", "-nostats",
            "-i", str(input_video),
            "-vf", vf,
            "-c:v", encoder, *encode_args,
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(output_video),
        ]
        log(f"[AutoSu] ffmpeg burn attempt encoder={encoder}")
        try:
            from ._common import get_ffmpeg_path as _gfp
            from ._common import _env_float
            timeout_sec = _env_float("APP_AUTOSU_FFMPEG_TIMEOUT_SEC", 3600.0)
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout_sec
            )
            if proc.returncode == 0 and output_video.exists():
                template_info["resolved_template_id"] = str(getattr(settings, "subtitle_template_id", "default"))
                template_info["randomized"] = False
                template_info["random_seed"] = ""
                return True, "", encoder, encoder != initial_encoder, template_info
            last_err = (proc.stderr or proc.stdout or "")[-1500:]
            log(f"[AutoSu][WARN] ffmpeg burn failed with encoder={encoder}: {last_err[:300]}")
        except subprocess.TimeoutExpired:
            last_err = f"[ffmpeg burn] timeout after {timeout_sec:.0f}s"
            log(f"[AutoSu][WARN] {last_err}")
        except Exception as exc:
            last_err = f"[ffmpeg burn] exception: {exc}"
            log(f"[AutoSu][WARN] {last_err}")
    return False, last_err or "all encoders failed", "", True, template_info
