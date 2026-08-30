"""ffmpeg burn pipeline — encode chain: libx264 -> h264_nvenc -> mpeg4."""
from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

logger = logging.getLogger(__name__)


@dataclass
class Encoder:
    name: str
    args: list[str]


def _encoders_chain() -> list[Encoder]:
    """Encoder fallback chain. Each entry: name + extra ffmpeg args."""
    return [
        Encoder("libx264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]),
        Encoder("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p4"]),
        Encoder("mpeg4", ["-c:v", "mpeg4", "-q:v", "5"]),
    ]


def _ass_header(template_text: str) -> str:
    lines = template_text.splitlines()
    out: list[str] = []
    in_events = False
    for ln in lines:
        if ln.strip().startswith("[Events]"):
            in_events = True
            out.append(ln)
            continue
        if in_events:
            if ln.startswith("Format:") or ln.startswith("Dialogue:"):
                continue
        out.append(ln)
    return "\n".join(out)


def _ass_dialogue(start: float, end: float, text: str) -> str:
    def fmt(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t - h * 3600 - m * 60
        return f"{h:d}:{m:02d}:{s:05.2f}"

    safe = text.replace("\n", "\\N").replace("\r", "")
    return f"Dialogue: 0,{fmt(start)},{fmt(end)},Default,,0,0,0,,{safe}"


def cues_to_ass(cues: Iterable[dict], template_path: Path) -> str:
    template_text = template_path.read_text(encoding="utf-8")
    header = _ass_header(template_text)
    body = "\n".join(_ass_dialogue(float(c["start"]), float(c["end"]), c["text"]) for c in cues)
    return header.rstrip() + "\n" + body + "\n"


def _list_encoders(ffmpeg_path: str) -> set[str]:
    try:
        out = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=15,
        )
        names: set[str] = set()
        for line in out.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[0].endswith("V"):
                names.add(parts[1])
            elif len(parts) >= 2 and parts[0].endswith("A"):
                names.add(parts[1])
        return names
    except Exception:
        return set()


async def burn_subtitles(
    video_path: str,
    cues: list[dict],
    output_path: str,
    ffmpeg_path: str,
    ass_template: Path,
    progress: Callable[[float, str], None] | None = None,
) -> str:
    """Burn subtitles into video using ffmpeg. Returns output path."""
    import os
    out_p = Path(output_path)
    # ffmpeg's `ass=` filter in Windows eats backslashes and trips over
    # drive-letter colons. Workaround: chdir to the output dir, write ASS
    # next to the video with a relative filename, then pass the bare name.
    out_dir = out_p.resolve().parent
    work_ass = out_dir / f"clipforge_{out_p.stem}.ass"
    work_ass.write_text(cues_to_ass(cues, ass_template), encoding="utf-8")
    ass_arg = work_ass.name  # bare filename (no path) — ffmpeg accepts this
    # Keep absolute path of video + output too, then chdir to out_dir for the call.
    video_abs = str(Path(video_path).resolve())
    output_abs = str(out_p.resolve())

    available = _list_encoders(ffmpeg_path)
    chain = [e for e in _encoders_chain() if e.name in available]
    if not chain:
        chain = [_encoders_chain()[0]]

    last_err: str = ""
    for enc in chain:
        cmd = [
            ffmpeg_path, "-y",
            "-i", video_abs,
            "-vf", f"ass={ass_arg}",
            "-c:a", "copy",
            *enc.args,
            "-movflags", "+faststart",
            output_abs,
        ]
        logger.info("burn try encoder=%s", enc.name)
        if progress:
            progress(0.05, f"burn with {enc.name}")
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(out_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=900)
        except asyncio.TimeoutError:
            proc.kill()
            last_err = "ffmpeg timeout"
            continue

        if proc.returncode == 0 and Path(output_abs).exists():
            if progress:
                progress(1.0, f"burned with {enc.name}")
            work_ass.unlink(missing_ok=True)
            return output_abs

        last_err = stderr.decode("utf-8", errors="ignore")[-400:]
        logger.warning("encoder %s failed: %s", enc.name, last_err)

    work_ass.unlink(missing_ok=True)
    raise RuntimeError(f"all encoders failed; last error: {last_err}")
