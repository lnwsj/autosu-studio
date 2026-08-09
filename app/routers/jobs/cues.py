"""Subtitle cues editor endpoints (in-browser edit + re-burn).

GET    /api/jobs/{job_id}/cues        — return cues (edited takes precedence)
PUT    /api/jobs/{job_id}/cues        — save edited cues to cues_edited.json
DELETE /api/jobs/{job_id}/cues        — remove cues_edited.json (revert to original)
GET    /api/jobs/{job_id}/cues/files  — info about which files exist
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ...config import OUTPUT_DIR
from ...core.engine.pipeline import _load_cues_json, _write_cues_json
from ...services import job_service
from ...deps import get_current_user

router = APIRouter(prefix="/api/jobs")


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class CueItem(BaseModel):
    start: float = Field(..., ge=0.0, description="Cue start time (seconds)")
    end: float = Field(..., gt=0.0, description="Cue end time (seconds)")
    text: str = Field(..., min_length=0, description="Subtitle text")


class CuesPayload(BaseModel):
    cues: list[CueItem] = Field(..., description="List of cues")
    source: str = Field(
        "edited",
        description="Where these cues came from (edited|original)",
    )


class CuesFileInfo(BaseModel):
    has_original: bool
    has_edited: bool
    original_path: str | None = None
    edited_path: str | None = None
    cue_count: int = 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _job_output_dir(user_id: int, job_id: str) -> Path:
    return OUTPUT_DIR / str(user_id) / job_id


def _find_canonical_cues(out_dir: Path) -> Path | None:
    """Find the engine-written cues.json (e.g. ...autosu.cues.json in withsub/)."""
    withsub = out_dir / "withsub"
    if not withsub.exists():
        return None
    candidates = sorted(withsub.glob("*.autosu.cues.json"))
    return candidates[0] if candidates else None


def _validate_cues(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort + dedupe + validate cues. Raises 400 on bad data."""
    if not isinstance(cues, list):
        raise HTTPException(400, detail="cues must be a list")
    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(cues):
        if not isinstance(item, dict):
            raise HTTPException(400, detail=f"cues[{idx}] must be an object")
        try:
            s = float(item.get("start") or 0.0)
            e = float(item.get("end") or 0.0)
            t = str(item.get("text") or "")
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, detail=f"cues[{idx}] bad types: {exc}")
        if e <= s:
            raise HTTPException(400, detail=f"cues[{idx}] end must be > start (got {s}→{e})")
        cleaned.append({"start": round(s, 3), "end": round(e, 3), "text": t})
    # Sort by start time
    cleaned.sort(key=lambda c: c["start"])
    return cleaned


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/{job_id}/cues/files", response_model=CuesFileInfo)
def cues_file_info(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> CuesFileInfo:
    """Return info about which cue files exist for a job."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    out_dir = _job_output_dir(int(user["id"]), job_id)
    edited = out_dir / "cues_edited.json"
    orig = _find_canonical_cues(out_dir)
    loaded = _load_cues_json(edited)
    if not loaded and orig:
        loaded = _load_cues_json(orig)
    loaded = loaded or []
    return CuesFileInfo(
        has_original=orig is not None and orig.exists(),
        has_edited=edited.exists(),
        original_path=str(orig) if orig else None,
        edited_path=str(edited) if edited.exists() else None,
        cue_count=len(loaded),
    )


@router.get("/{job_id}/cues", response_model=CuesPayload)
def get_cues(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> CuesPayload:
    """Return current cues for a job. Edited cues (if present) take precedence."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    out_dir = _job_output_dir(int(user["id"]), job_id)
    edited = out_dir / "cues_edited.json"
    orig = _find_canonical_cues(out_dir)
    # Edited takes precedence
    if edited.exists():
        loaded = _load_cues_json(edited)
        if loaded:
            return CuesPayload(
                cues=[
                    CueItem(start=s, end=e, text=t) for s, e, t in loaded
                ],
                source="edited",
            )
    if orig is not None and orig.exists():
        loaded = _load_cues_json(orig)
        if loaded:
            return CuesPayload(
                cues=[
                    CueItem(start=s, end=e, text=t) for s, e, t in loaded
                ],
                source="original",
            )
    raise HTTPException(404, detail="no cues available — run the job first")


@router.put("/{job_id}/cues", response_model=CuesPayload)
def put_cues(
    job_id: str,
    payload: CuesPayload,
    user: Annotated[dict, Depends(get_current_user)],
) -> CuesPayload:
    """Save edited cues to cues_edited.json (overrides ASR on next re-burn)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    out_dir = _job_output_dir(int(user["id"]), job_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Validate
    raw = [c.model_dump() for c in payload.cues]
    cleaned = _validate_cues(raw)
    if not cleaned:
        raise HTTPException(400, detail="cues cannot be empty")
    # Write
    edited = out_dir / "cues_edited.json"
    cues_tuples = [(c["start"], c["end"], c["text"]) for c in cleaned]
    _write_cues_json(cues_tuples, edited)
    return CuesPayload(cues=[CueItem(**c) for c in cleaned], source="edited")


@router.delete("/{job_id}/cues", response_model=CuesFileInfo)
def delete_cues(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> CuesFileInfo:
    """Remove cues_edited.json — reverts to original (re-burn will re-transcribe)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    out_dir = _job_output_dir(int(user["id"]), job_id)
    edited = out_dir / "cues_edited.json"
    if edited.exists():
        try:
            edited.unlink()
        except Exception as exc:
            raise HTTPException(500, detail=f"failed to delete: {exc}")
    orig = _find_canonical_cues(out_dir)
    loaded = (_load_cues_json(orig) if orig else None) or []
    return CuesFileInfo(
        has_original=orig is not None and orig.exists(),
        has_edited=False,
        original_path=str(orig) if orig else None,
        edited_path=None,
        cue_count=len(loaded),
    )
