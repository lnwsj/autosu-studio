"""Timeline Studio — core business logic (process, reburn, SRT write).

Public API:
- process_all_clips(user_id, job_id) — AI transcribe + burn each clip
- reburn_clip(user_id, job_id, clip_index) — re-burn with current cues
- write_srt_file(srt_path, cues) — write SRT from cue tuples
- parse_processed_cues(result) — extract cues from autosu engine result dict
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from ...core.autosu_engine import run_autosu_on_outputs
from ...core.autosu_settings import AutoSuSettings, load_autosu_settings
from ...db import _utc_now, get_connection, jload, transaction
from ...models.timeline import TimelineJobOut
from ._helpers import (
    MAX_CLIPS_PER_JOB,
    clip_dir,
    ensure_schema,
    row_to_job,
    timeline_output_dir,
)


def write_srt_file(srt_path: Path, cues: list[tuple[float, float, str]]) -> None:
    """Write cues as SRT file (HH:MM:SS,mmm format)."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)

    def fmt(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")

    with open(srt_path, "w", encoding="utf-8") as f:
        for i, (start, end, text) in enumerate(cues, 1):
            f.write(f"{i}\n{fmt(start)} --> {fmt(end)}\n{text}\n\n")


def parse_processed_cues(result: dict) -> list[tuple[float, float, str]]:
    """Extract cues from the autosu engine's output dict.

    result shape: {"results": [{"cues": [(start, end, text), ...]}]}
    Returns flat list of (start, end, text) tuples.
    """
    cues: list[tuple[float, float, str]] = []
    for r in result.get("results", []):
        for cue in r.get("cues", []):
            cues.append((float(cue[0]), float(cue[1]), str(cue[2])))
    return cues


def process_all_clips(user_id: int, job_id: str) -> TimelineJobOut:
    """Run AI transcription + burn subtitles for every clip in the job (sequentially).

    Returns a TimelineJobOut with the final state. Errors per-clip are persisted
    in the row's `error` column, but processing continues to the next clip.
    """
    ensure_schema()
    # Use one connection for the whole setup (MySQL REPEATABLE READ safe)
    with transaction() as conn:
        job_row = conn.execute(
            "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
        ).fetchone()
        if not job_row:
            raise ValueError(f"Timeline job {job_id} not found")
        if job_row["status"] not in ("created", "done", "error"):
            raise ValueError(f"Job in status: {job_row['status']}")
        clip_rows = conn.execute(
            "SELECT * FROM timeline_clips WHERE job_id = %s ORDER BY clip_index",
            (job_id,),
        ).fetchall()
        if not clip_rows:
            raise ValueError("No clips to process")
        now = _utc_now()
        conn.execute(
            "UPDATE timeline_jobs SET status = 'processing', started_at = %s, updated_at = %s, "
            "processed_clips = 0 WHERE id = %s",
            (now, now, job_id),
        )
        for c in clip_rows:
            conn.execute(
                "UPDATE timeline_clips SET status = 'processing', updated_at = %s WHERE id = %s",
                (now, c["id"]),
            )

    # Process each clip (commit between clips so partial work survives crashes)
    settings = jload(job_row["settings_json"], {}) if "settings_json" in job_row.keys() else {}
    settings_obj = AutoSuSettings.from_dict(settings)
    output_root = timeline_output_dir(user_id, job_id)
    processed = 0
    for c in clip_rows:
        clip_idx = int(c["clip_index"])
        input_path = Path(c["file_path"])
        if not input_path.exists():
            with transaction() as conn2:
                conn2.execute(
                    "UPDATE timeline_clips SET status = 'error', error = 'file missing', updated_at = %s WHERE id = %s",
                    (_utc_now(), c["id"]),
                )
            continue
        try:
            result = run_autosu_on_outputs(
                [str(input_path)],
                settings_obj,
                output_root=output_root / f"clip_{clip_idx:02d}",
            )
            cues = parse_processed_cues(result)
            cues_json = json.dumps(cues, ensure_ascii=False)
            srt_path = str(output_root / f"clip_{clip_idx:02d}" / "input.srt")
            ass_path = str(output_root / f"clip_{clip_idx:02d}" / "input.ass")
            mp4_path = str(output_root / f"clip_{clip_idx:02d}" / "input_burned.mp4")
            with transaction() as conn:
                conn.execute(
                    "UPDATE timeline_clips SET status = 'done', cues_json = %s, srt_path = %s, "
                    "ass_path = %s, output_path = %s, updated_at = %s WHERE id = %s",
                    (cues_json, srt_path, ass_path, mp4_path, _utc_now(), c["id"]),
                )
            processed += 1
        except Exception as e:
            with transaction() as conn:
                conn.execute(
                    "UPDATE timeline_clips SET status = 'error', error = %s, updated_at = %s WHERE id = %s",
                    (str(e)[:500], _utc_now(), c["id"]),
                )

    final_status = "done" if processed > 0 else "error"
    err = "" if processed == len(clip_rows) else f"Only {processed}/{len(clip_rows)} clips processed"
    with transaction() as conn:
        conn.execute(
            "UPDATE timeline_jobs SET status = %s, processed_clips = %s, finished_at = %s, "
            "updated_at = %s, error = %s WHERE id = %s",
            (final_status, processed, _utc_now(), _utc_now(), err, job_id),
        )
    return TimelineJobOut(
        id=job_id,
        user_id=user_id,
        status=final_status,
        total_clips=len(clip_rows),
        processed_clips=processed,
        settings=settings,
        error=err,
        created_at=str(job_row.get("created_at", "")),
        updated_at=_utc_now(),
        started_at=str(job_row.get("started_at", "")),
        finished_at=_utc_now(),
    )


def reburn_clip(user_id: int, job_id: str, clip_index: int) -> dict:
    """Re-burn subtitles for one clip using its current cues (no re-transcribe).

    Returns the updated clip row dict. Raises ValueError on bad state.
    """
    ensure_schema()
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise ValueError("Job not found")
    clip_row = get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s AND clip_index = %s",
        (job_id, clip_index),
    ).fetchone()
    if not clip_row:
        raise ValueError("Clip not found")
    if not clip_row["file_path"]:
        raise ValueError("Clip has no video file")
    input_path = Path(clip_row["file_path"])
    settings = jload(job_row["settings_json"], {}) if "settings_json" in job_row.keys() else {}
    settings_obj = AutoSuSettings.from_dict(settings)
    output_root = timeline_output_dir(user_id, job_id) / f"clip_{clip_index:02d}"
    cues = jload(clip_row["cues_json"], [])
    if not cues:
        raise ValueError("No cues to burn")
    # Re-write SRT with current cues
    srt_path = output_root / "input.srt"
    write_srt_file(srt_path, [(float(s), float(e), str(t)) for s, e, t in cues])
    # Use the autosu engine to burn
    result = run_autosu_on_outputs(
        [str(input_path)],
        settings_obj,
        output_root=output_root,
    )
    new_mp4 = str(output_root / "input_burned.mp4")
    with transaction() as conn:
        conn.execute(
            "UPDATE timeline_clips SET status = 'done', output_path = %s, updated_at = %s WHERE id = %s",
            (new_mp4, _utc_now(), clip_row["id"]),
        )
    new_row = get_connection().execute(
        "SELECT * FROM timeline_clips WHERE id = %s", (clip_row["id"],)
    ).fetchone()
    return dict(new_row)
