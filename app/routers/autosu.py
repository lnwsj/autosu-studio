"""
AutoSu router — /api/autosu/{settings, templates, runtime, suggest-templates}
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from ..deps import get_current_user, require_admin
from ..models.autosu import (
    AutoSuSettings as AutoSuSettingsModel,
    AutoSuSettingsResponse,
    AutoSuSettingsUpdate,
    AutoSuRuntime,
)
from ..services import autosu_service


logger = logging.getLogger("autosu.suggest")


router = APIRouter(prefix="/api/autosu", tags=["autosu"])


@router.get("/settings", response_model=AutoSuSettingsResponse)
def get_settings(_: Annotated[dict, Depends(get_current_user)]) -> AutoSuSettingsResponse:
    return autosu_service.get_settings()


@router.put("/settings", response_model=AutoSuSettingsModel)
def update_settings(
    payload: AutoSuSettingsUpdate,
    _: Annotated[dict, Depends(require_admin)],
) -> AutoSuSettingsModel:
    return autosu_service.update_settings(payload)


@router.get("/templates")
def get_templates(_: Annotated[dict, Depends(get_current_user)]) -> dict:
    return {"templates": [t.model_dump() for t in autosu_service.list_templates()]}


@router.get("/runtime", response_model=AutoSuRuntime)
def get_runtime(_: Annotated[dict, Depends(get_current_user)]) -> AutoSuRuntime:
    return autosu_service.get_runtime()


@router.post("/suggest-templates")
def suggest_templates(
    payload: dict,
    _: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """AI template picker — given video metadata, ask M3 to recommend
    3 templates that would best fit the content.

    Request body:
      {
        "filename": "my_tiktok_dance.mp4",
        "file_size_bytes": 5000000,
        "duration_sec": 30,
        "language": "th"  // optional
      }

    Response:
      {
        "suggestions": [
          {"template_id": "yellow_pop", "name": "Yellow Pop",
           "reason": "Short, punchy vertical video — yellow pops on phone screens"},
          ...
        ]
      }
    """
    from ..core.autosu_settings import AUTOSU_SUBTITLE_TEMPLATE_CATALOG
    import json as _json
    import os
    import re
    import urllib.request

    filename = str(payload.get("filename") or "").strip()
    file_size = int(payload.get("file_size_bytes") or 0)
    duration = float(payload.get("duration_sec") or 0)
    language = str(payload.get("language") or "auto").strip().lower()
    api_key = os.getenv("MINIMAX_API_KEY", "").strip()
    base_url = os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io").strip()
    model_name = os.getenv("MINIMAX_MODEL", "MiniMax-M3").strip() or "MiniMax-M3"

    # Build the catalog summary for the prompt
    catalog_lines = []
    for t in AUTOSU_SUBTITLE_TEMPLATE_CATALOG:
        catalog_lines.append(f"- id={t['id']} | name={t['name']} | {t['description']}")
    catalog_text = "\n".join(catalog_lines)

    # Heuristic: infer aspect ratio / vertical vs horizontal from filename
    aspect_hint = "unknown"
    fn_lower = filename.lower()
    if any(t in fn_lower for t in ("tiktok", "reel", "short", "ig_", "vertical", "snap", "yt_short")):
        aspect_hint = "vertical/short-form (9:16)"
    elif any(t in fn_lower for t in ("youtube", "yt_", "long", "tutorial", "review", "vlog")):
        aspect_hint = "horizontal/long-form (16:9)"

    # Duration category
    if duration <= 0:
        duration_cat = "unknown"
    elif duration < 30:
        duration_cat = "very short (<30s) — punchy, hook-driven"
    elif duration < 120:
        duration_cat = "short (30s-2min) — social/feed"
    elif duration < 600:
        duration_cat = "medium (2-10min) — explainer/review"
    else:
        duration_cat = "long (>10min) — podcast/lecture/vlog"

    prompt = (
        f"You are a video subtitle style expert. Based on the following video metadata, "
        f"recommend the best 3 subtitle template IDs from the catalog.\n\n"
        f"Video info:\n"
        f"  Filename: {filename or '(no name)'}\n"
        f"  Size: {file_size // 1024 if file_size else '?'}KB\n"
        f"  Duration: {duration:.1f}s ({duration_cat})\n"
        f"  Language: {language}\n"
        f"  Format hint: {aspect_hint}\n\n"
        f"Template catalog:\n{catalog_text}\n\n"
        f"Reply with ONLY a JSON array of 3 objects, like:\n"
        f'[{{"id": "yellow_pop", "reason": "Short vertical → bright, attention-grabbing"}}, '
        f'{{"id": "default", "reason": "..."}}, '
        f'{{"id": "neon", "reason": "..."}}]\n'
        f"Make each reason 8-15 words. Only return the JSON array, no other text."
    )

    # Try to call M3; fall back to heuristic if it fails
    if not api_key:
        logger.info("No MINIMAX_API_KEY — using heuristic for suggest-templates")
    else:
        try:
            body = _json.dumps({
                "model": model_name,
                "messages": [
                    {"role": "system", "content": "You are a concise video style recommender. Reply only with valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                "max_completion_tokens": 400,
            }).encode()
            req = urllib.request.Request(
                f"{base_url.rstrip('/')}/v1/chat/completions",
                data=body,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = _json.loads(resp.read().decode())
            content = (raw.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
            # Strip <think>...</think> blocks
            content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
            # Extract JSON array
            m = re.search(r"\[[\s\S]*\]", content)
            if not m:
                raise ValueError("no JSON array in response")
            arr = _json.loads(m.group(0))
            # Build suggestions with full template info
            cat_by_id = {t["id"]: t for t in AUTOSU_SUBTITLE_TEMPLATE_CATALOG}
            suggestions = []
            for item in arr[:3]:
                tid = str(item.get("id") or "").strip()
                if tid not in cat_by_id:
                    continue
                t = cat_by_id[tid]
                suggestions.append({
                    "template_id": tid,
                    "name": t["name"],
                    "description": t["description"],
                    "sample_class": t["sample_class"],
                    "reason": str(item.get("reason") or "").strip()[:120],
                })
            if len(suggestions) >= 1:
                return {"suggestions": suggestions, "source": "ai"}
        except Exception as exc:
            logger.warning("AI suggest-templates failed: %s", exc)

    # Heuristic fallback
    suggestions = []
    cat_by_id = {t["id"]: t for t in AUTOSU_SUBTITLE_TEMPLATE_CATALOG}
    if "tiktok" in fn_lower or "reel" in fn_lower or "short" in fn_lower:
        suggestions = [
            ("yellow_pop", "Punchy yellow caption — built for short-form vertical"),
            ("neon", "Eye-catching glow for quick cuts"),
            ("comic_burst", "Bold hooks for first 3 seconds"),
        ]
    elif "tutorial" in fn_lower or "review" in fn_lower or "lesson" in fn_lower:
        suggestions = [
            ("box", "Clean box style — readable for educational content"),
            ("white_shadow", "Minimal white for technical topics"),
            ("default", "Universal clean look"),
        ]
    elif "vlog" in fn_lower or "podcast" in fn_lower or "interview" in fn_lower:
        suggestions = [
            ("soft_pastel", "Gentle on long-form talking heads"),
            ("white_shadow", "Quiet, doesn't distract from speaker"),
            ("default", "Classic safe choice"),
        ]
    elif "sale" in fn_lower or "promo" in fn_lower or "ads" in fn_lower:
        suggestions = [
            ("red_alert", "Urgency color for promotional content"),
            ("orange_sale", "Warm attention-grabber"),
            ("yellow_pop", "Bright CTA friendly"),
        ]
    else:
        # Generic: medium-sized, safe picks
        suggestions = [
            ("default", "Universal clean white-on-black"),
            ("yellow_pop", "Modern social-media favorite"),
            ("neon", "Trendy glow if you want more pop"),
        ]
    out = []
    for tid, reason in suggestions:
        if tid in cat_by_id:
            t = cat_by_id[tid]
            out.append({
                "template_id": tid,
                "name": t["name"],
                "description": t["description"],
                "sample_class": t["sample_class"],
                "reason": reason,
            })
    return {"suggestions": out, "source": "heuristic"}
