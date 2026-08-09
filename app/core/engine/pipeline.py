"""AutoSu engine — main pipeline orchestrator.

Public:
- autosu_release_all — release all cached ASR models
- run_autosu_on_outputs — main entry point: transcribe + spellfix + burn
"""
from __future__ import annotations

import gc
import json
import logging
from pathlib import Path
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import (
    CancelCheck,
    LogCallback,
    _cancel_false,
    _noop,
    get_memory_stats,
    scrub_model_names,
)
from .burn import _run_ffmpeg_burn, _write_srt
from .encoder import _normalize_encoder_name, _resolve_autosu_encoder_chain
from .minimax_api import _apply_minimax_spellfix
from .pathumma import _pathumma_release_cached_models
from .templates import _normalize_runner_template_id
from .transcribe import _extract_cues
from .whisper import (
    _WHISPER_MODEL_CACHE,
    _whisper_cache_snapshot,
    _whisper_release_cached_models,
    _whisper_unload_after_run_enabled,
)


_PATHUMMA_MODEL_CACHE: dict[str, tuple[Any, Any, float]] = {}


def autosu_release_all(*, log: LogCallback | None = None) -> dict[str, int]:
    """Release all cached ASR models."""
    log = log or (lambda m: None)
    w = _whisper_release_cached_models(
        list(_WHISPER_MODEL_CACHE.keys()), log=log, reason="manual"
    )
    p = _pathumma_release_cached_models(
        list(_PATHUMMA_MODEL_CACHE.keys()), log=log, reason="manual"
    )
    return {
        "whisper_released": w,
        "pathumma_released": p,
        "remaining_cached": len(_WHISPER_MODEL_CACHE) + len(_PATHUMMA_MODEL_CACHE),
    }


# ---------------------------------------------------------------------------
# Cues JSON helpers (for the in-browser editor + retry-phase burn)
# ---------------------------------------------------------------------------
def _write_cues_json(cues: list[tuple[float, float, str]], json_path: Path) -> None:
    """Write cues to a JSON file consumable by the editor.

    Format: [{"start": 0.5, "end": 2.3, "text": "..."}, ...]
    """
    payload = [
        {"start": float(s), "end": float(e), "text": str(t or "")}
        for s, e, t in cues
    ]
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_cues_json(json_path):
    """Read cues back from a JSON file. Returns None if file missing/invalid."""
    from pathlib import Path
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    cues = []
    for item in (raw or []):
        if not isinstance(item, dict):
            continue
        s = float(item.get("start") or 0.0)
        e = float(item.get("end") or 0.0)
        t = str(item.get("text") or "")
        if e > s and t.strip():
            cues.append((s, e, t))
    return cues or None




def run_autosu_on_outputs(
    output_paths: list[str],
    settings: AutoSuSettings,
    *,
    output_root: str | Path | None = None,
    log_cb: LogCallback | None = None,
    cancel_check: CancelCheck | None = None,
    preset_cues: list[tuple[float, float, str]] | None = None,
) -> dict[str, Any]:
    """Main entry: for each input, transcribe → spellfix → burn subtitle → return result.

    If ``preset_cues`` is provided AND there's exactly one input, the ASR step is
    skipped and the preset cues are used directly. This powers the
    "save & re-burn" flow for the in-browser subtitle editor.
    """
    _raw_log = log_cb or _noop
    log = lambda m: _raw_log(scrub_model_names(m)) if m else _raw_log("")
    cancelled = cancel_check or _cancel_false
    from ._common import get_ffmpeg_path
    ffmpeg_exe = get_ffmpeg_path()
    initial_encoder, encoder_chain = _resolve_autosu_encoder_chain(ffmpeg_exe)
    log(f"[AutoSu] encoder chain resolved initial={initial_encoder} chain={encoder_chain}")
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    generated_outputs: list[str] = []
    used_encoders: list[str] = []
    fallback_used = False
    resolved_output_root = Path(output_root).resolve() if output_root else None
    name_hits: dict[str, int] = {}
    for raw_path in output_paths:
        if cancelled():
            errors.append("cancelled before subtitle burn")
            break
        src = Path(str(raw_path or "")).resolve()
        if not src.exists() or not src.is_file():
            msg = f"skip missing output: {src}"
            log(f"[AutoSu] {msg}")
            errors.append(msg)
            continue
        base_stem = src.stem or "video"
        stem_key = base_stem.lower()
        stem_hit = int(name_hits.get(stem_key, 0))
        name_hits[stem_key] = stem_hit + 1
        stem_suffix = f"_{stem_hit + 1}" if stem_hit > 0 else ""
        output_stem = f"{base_stem}{stem_suffix}"
        withsub_dir = (resolved_output_root / "withsub") if resolved_output_root else (src.parent / "withsub")
        srt_path = withsub_dir / f"{output_stem}.autosu.srt"
        out_path = withsub_dir / f"{output_stem}.autosu.mp4"
        item: dict[str, Any] = {
            "input": str(src), "srt_path": str(srt_path), "output": str(out_path),
            "ok": False, "error": "",
            "initial_encoder": initial_encoder, "used_encoder": "", "encoder_fallback_used": False,
            "template_requested": _normalize_runner_template_id(getattr(settings, "subtitle_template_id", "default")),
            "template_resolved": "", "template_randomized": False, "template_random_seed": "",
        }
        try:
            withsub_dir.mkdir(parents=True, exist_ok=True)
            # If preset_cues was provided, skip ASR entirely (re-burn from editor)
            if preset_cues is not None and len(output_paths) == 1:
                cues = list(preset_cues)
                log(f"[AutoSu] using {len(cues)} preset cues (skipping ASR)")
            else:
                log(f"[AutoSu] transcribing: {src.name}")
                cues, err = _extract_cues(src, settings, log)
                if err:
                    item["error"] = err
                    errors.append(f"{src.name}: {err}")
                    items.append(item)
                    continue
            cues = _apply_minimax_spellfix(cues, settings, log)
            _write_srt(cues, srt_path)
            # Save cues as JSON for the in-browser editor + retry-phase
            try:
                cues_json_path = withsub_dir / f"{output_stem}.autosu.cues.json"
                _write_cues_json(cues, cues_json_path)
                log(f"[AutoSu] cues saved to {cues_json_path.name}")
            except Exception as _cje:
                log(f"[AutoSu][WARN] cues json write failed: {_cje}")
            # Free ASR/Pathumma VRAM before burn
            try:
                _pathumma_release_cached_models(
                    list(_PATHUMMA_MODEL_CACHE.keys()),
                    log=log, reason="pre-burn-vram-free",
                )
            except Exception as _prm_exc:
                log(f"[AutoSu][WARN] pathumma cache release failed: {_prm_exc}")
            gc.collect()
            try:
                import torch as _torch_burn
                if _torch_burn.cuda.is_available():
                    _torch_burn.cuda.empty_cache()
                free_mb, total_mb = _torch_burn.cuda.mem_get_info() if hasattr(_torch_burn.cuda, "mem_get_info") else (0, 0)
                log(f"[AutoSu] freed ASR VRAM before burn (free={free_mb/1024/1024:.0f}MB / total={total_mb/1024/1024:.0f}MB)")
            except Exception as _exc_burn:
                log(f"[AutoSu][WARN] pre-burn VRAM free failed: {_exc_burn}")
            log(f"[AutoSu] burning subtitle: {src.name}")
            ok, burn_err, used_encoder, encoder_fallback, template_info = _run_ffmpeg_burn(
                src, srt_path, cues, out_path, settings,
                initial_encoder=initial_encoder, encoder_chain=encoder_chain,
                log=log, cancel_check=cancelled,
            )
            item["used_encoder"] = used_encoder
            item["encoder_fallback_used"] = bool(encoder_fallback)
            item["template_requested"] = str(template_info.get("requested_template_id") or item["template_requested"])
            item["template_resolved"] = str(template_info.get("resolved_template_id") or "")
            item["template_randomized"] = bool(template_info.get("randomized", False))
            item["template_random_seed"] = str(template_info.get("random_seed") or "")
            if not ok:
                item["error"] = burn_err
                errors.append(f"{src.name}: {burn_err}")
                items.append(item)
                continue
            item["ok"] = True
            used_encoders.append(_normalize_encoder_name(used_encoder) or "libx264")
            fallback_used = fallback_used or bool(encoder_fallback)
            generated_outputs.append(str(out_path))
            for ext in (".ass", ".srt"):
                sidecar = Path(str(out_path).replace(".mp4", ext))
                if sidecar.exists():
                    generated_outputs.append(str(sidecar))
        except Exception as exc:
            import traceback as _tb2
            item["error"] = str(exc)
            errors.append(f"{src.name}: {exc}")
            log(f"[AutoSu] pathumma burn failed: {exc}\n{_tb2.format_exc()[:2000]}")
        items.append(item)
    succeeded = sum(1 for item in items if item.get("ok"))
    failed = sum(1 for item in items if not item.get("ok"))
    normalized_used = [_normalize_encoder_name(enc) for enc in used_encoders if _normalize_encoder_name(enc)]
    if not normalized_used:
        final_used_encoder = _normalize_encoder_name(initial_encoder) or "libx264"
    elif len(set(normalized_used)) == 1:
        final_used_encoder = normalized_used[0]
    else:
        final_used_encoder = "mixed(" + ",".join(sorted(set(normalized_used))) + ")"
    if _whisper_unload_after_run_enabled():
        _whisper_release_cached_models(
            list(_WHISPER_MODEL_CACHE.keys()),
            log=log,
            reason="run-complete",
        )
    return {
        "attempted": len(items),
        "succeeded": succeeded,
        "failed": failed,
        "outputs": generated_outputs,
        "items": items,
        "errors": errors,
        "initial_encoder": _normalize_encoder_name(initial_encoder) or "libx264",
        "used_encoder": final_used_encoder,
        "encoder_fallback_used": bool(fallback_used),
        "whisper_cache": _whisper_cache_snapshot(),
    }
