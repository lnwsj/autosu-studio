"""Subtitle template preview — render a 5s sample with a chosen template.

Endpoint: GET /api/subtitle/preview/{template_id}

Returns the URL of a short MP4 showing the template applied to a sample
demo video. Results are cached on disk forever (templates don't change
often) so the first call takes ~3-5s, subsequent calls are instant.

This is read-only (uses the demo.mp4 from data/preview/) so it's safe to
expose to logged-in users without any rate-limiting concerns.
"""
from __future__ import annotations

import hashlib
import logging
import re
import shutil
import time
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ..config import DATA_DIR
from ..core.autosu_engine import _run_ffmpeg_burn
from ..core.autosu_settings import (
    AUTOSU_SUBTITLE_TEMPLATE_IDS,
    AutoSuSettings,
)
from ..deps import get_current_user


logger = logging.getLogger("autosu.preview")

router = APIRouter(prefix="/api/subtitle", tags=["subtitle"])

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PREVIEW_DIR = DATA_DIR / "preview"
DEMO_VIDEO = PREVIEW_DIR / "demo.mp4"

# Hardcoded sample SRT (5s, 2 cues, Thai + English, mixed)
_PREVIEW_SRT_TEXT = """1
00:00:00,500 --> 00:00:02,500
สวัสดีครับ นี่คือตัวอย่าง

2
00:00:03,000 --> 00:00:05,000
Hello this is a sample
"""


def _ensure_demo() -> None:
    """Generate the demo.mp4 if it doesn't exist."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    if DEMO_VIDEO.exists() and DEMO_VIDEO.stat().st_size > 10_000:
        return
    import subprocess

    ffmpeg_exe = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    cmd = [
        ffmpeg_exe, "-y",
        "-f", "lavfi",
        "-i", "testsrc2=size=1280x720:rate=24:duration=5",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(DEMO_VIDEO),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            logger.error("demo.mp4 gen failed: %s", result.stderr[-500:])
    except Exception as exc:
        logger.error("demo.mp4 gen exception: %s", exc)


def _make_settings(template_id: str, font_path: str | None, font_color: str | None) -> AutoSuSettings:
    """Build a minimal AutoSuSettings for preview rendering."""
    settings = AutoSuSettings(
        enabled=True,
        model_name="tiny",
        subtitle_template_id=template_id,
        language="auto",
        position="bottom",
        position_percent=80,
        font_size=42,
        font_color=font_color or "#FFFFFF",
        border_color="#000000",
        background_color="#000000",
        background_opacity=20,
        font_path=font_path or "",
        max_words_per_line=4,
        max_syllables_per_line=6,
        speech_check_before_burn=False,
        ai_spellfix_before_burn=False,
    )
    return settings


def _render_preview(template_id: str, font_path: str | None, font_color: str | None) -> Path:
    """Render a single template preview, with disk cache."""
    _ensure_demo()
    if not DEMO_VIDEO.exists():
        raise HTTPException(500, detail="demo video unavailable")

    # Cache key includes template + font + color
    key_parts = [template_id, font_path or "", font_color or ""]
    key = hashlib.md5("|".join(key_parts).encode()).hexdigest()[:12]
    out_path = PREVIEW_DIR / f"preview_{template_id}_{key}.mp4"
    srt_path = PREVIEW_DIR / f"preview_{template_id}_{key}.srt"

    if out_path.exists() and out_path.stat().st_size > 5_000:
        return out_path  # cache hit

    settings = _make_settings(template_id, font_path, font_color)
    srt_path.write_text(_PREVIEW_SRT_TEXT, encoding="utf-8")

    # Parse SRT back to cues
    cues: list[tuple[float, float, str]] = []
    for block in _PREVIEW_SRT_TEXT.strip().split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        try:
            t_start, t_end = lines[1].split(" --> ")
            h, m, s = t_start.split(":")
            start = int(h) * 3600 + int(m) * 60 + float(s.replace(",", "."))
            h, m, s = t_end.split(":")
            end = int(h) * 3600 + int(m) * 60 + float(s.replace(",", "."))
            text = " ".join(lines[2:]).strip()
            cues.append((start, end, text))
        except Exception:
            continue

    log_lines: list[str] = []

    def _log(msg: str) -> None:
        log_lines.append(msg)
        logger.info("preview burn: %s", msg)

    ok, err, used_enc, fallback, tinfo = _run_ffmpeg_burn(
        input_video=DEMO_VIDEO,
        srt_path=srt_path,
        cues=cues,
        output_video=out_path,
        settings=settings,
        initial_encoder="libx264",
        encoder_chain=["libx264"],
        log=_log,
        cancel_check=None,
    )
    if not ok:
        if out_path.exists():
            out_path.unlink()
        raise HTTPException(500, detail="preview_render_failed")
    return out_path


@router.get("/preview/{template_id}")
def get_template_preview(
    template_id: str,
    _: Annotated[dict, Depends(get_current_user)],
    font_path: Annotated[str | None, Query()] = None,
    font_color: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Render a 5-second preview for a subtitle template (cached)."""
    template_id = (template_id or "").strip().lower()
    if template_id not in AUTOSU_SUBTITLE_TEMPLATE_IDS:
        raise HTTPException(404, detail=f"unknown template: {template_id}")
    if font_path:
        raise HTTPException(400, detail="custom_font_path_not_supported")
    if font_color and not re.fullmatch(r"#[0-9A-Fa-f]{6}", font_color):
        raise HTTPException(400, detail="invalid_font_color")
    start = time.time()
    out_path = _render_preview(template_id, font_path, font_color)
    elapsed_ms = int((time.time() - start) * 1000)
    return {
        "template_id": template_id,
        "url": f"/preview/{out_path.name}",
        "size_bytes": out_path.stat().st_size,
        "render_ms": elapsed_ms,
        "cached": elapsed_ms < 100,
    }
