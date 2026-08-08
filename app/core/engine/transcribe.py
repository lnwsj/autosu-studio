"""AutoSu engine — main transcription entry points.

Public:
- _extract_cues — Whisper transcription (returns segment or word cues)
- _extract_cues_pathumma — Pathumma transcription (segment-only)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import LogCallback
from .karaoke import (
    _ass_raw_text,
    _is_ass_raw_text,
    _is_karaoke_template,
    _karaoke_ass_text,
    _strip_ass_raw_prefix,
)
from .pathumma import _get_pathumma_model_cached, _pathumma_transcribe
from .srt_ass import _normalize_text
from .thai import (
    _thai_segment_chunks,
    _timed_split_segment,
    _timed_split_segment_karaoke,
    _wrap_words,
    _wrap_words_karaoke,
)
from .whisper import _get_whisper_model_cached


def _extract_cues_pathumma(
    input_video: Path,
    settings: AutoSuSettings,
    device: str,
    log: LogCallback,
) -> tuple[list[tuple[float, float, str]], str]:
    """Sprint 4: Transcribe using Pathumma (Thai-specialized Whisper large-v3).

    Returns (cues, detected_language). Pathumma is segment-level only.
    """
    try:
        import torch
    except Exception as exc:
        return [], f"python-torch not available: {exc}"
    from ...config import settings as _app_settings
    pathumma_dir = getattr(settings, "pathumma_models_dir", None) or _app_settings.pathumma_models_dir
    if not pathumma_dir.exists():
        return [], (
            f"Pathumma model dir not found: {pathumma_dir}. "
            "Download with: huggingface_hub snapshot_download('nectec/Pathumma-whisper-th-large-v3', local_dir=str(pathumma_dir))"
        )
    lang = "th" if settings.language in ("th", "auto", "") else settings.language
    # Pathumma model cached (kept loaded for VRAM caching across calls)
    _get_pathumma_model_cached(str(pathumma_dir), device, log)
    try:
        raw_cues = _pathumma_transcribe(
            input_path=input_video,
            model_dir=str(pathumma_dir),
            device=device,
            language=lang,
            log=log,
        )
        if not isinstance(raw_cues, list):
            raw_cues = []
        # raw_cues is a list of (start, end, text) tuples
        log(f"[AutoSu] pathumma result cues={len(raw_cues)} first_text={(raw_cues[0][2] if raw_cues else '')[:60]!r}")
        if not raw_cues:
            return [], "pathumma produced no cues"
        log("[AutoSu] subtitle timing mode=segment (pathumma segment-level only)")
        cues: list[tuple[float, float, str]] = []
        max_words = max(1, int(settings.max_words_per_line or 4))
        karaoke_enabled = _is_karaoke_template(settings)
        if karaoke_enabled:
            max_words = min(3, max_words)
            log(f"[AutoSu] karaoke_highlight enabled: ASS kf, max_units_per_line={max_words}")
        max_syllables = max(1, int(getattr(settings, "max_syllables_per_line", 1) or 1))
        detected_language = lang
        block = max(1, int(getattr(settings, "max_words_per_line", 3) or 3))
        min_cue_dur = max(0.3, min(2.0, 0.5))
        log(f"[AutoSu] pathumma grouping: max_words_per_line={block} min_cue_dur={min_cue_dur}s")
        for cue in raw_cues:
            start, end, text = cue
            text = str(text or "").strip()
            if not text:
                continue
            start = float(start or 0.0)
            end = float(end or start + 0.1)
            chunks = _thai_segment_chunks(text, settings, log)
            if not chunks:
                chunks = [text]
            seg_dur = max(0.1, end - start)
            n = len(chunks)
            chunk_timing: list[tuple[float, float, str]] = []
            slot = seg_dur / max(1, n)
            for i, chunk in enumerate(chunks):
                cs = start + i * slot
                ce = start + (i + 1) * slot
                if (ce - cs) < min_cue_dur and i < n - 1:
                    ce = min(start + (i + 1) * slot, cs + min_cue_dur)
                chunk_timing.append((cs, ce, chunk))
            for i in range(0, n, block):
                grp = chunk_timing[i : i + block]
                if not grp:
                    continue
                g_start = grp[0][0]
                g_end = grp[-1][1]
                if (g_end - g_start) < min_cue_dur:
                    g_end = g_start + min_cue_dur
                g_text = " ".join(t for _, _, t in grp).strip()
                if g_text:
                    cues.append((g_start, g_end, g_text))
        if not cues:
            log("[AutoSu] pathumma: no cues produced")
            return [], "pathumma segments had no usable text"
        log(f"[AutoSu] pathumma: {len(cues)} cues produced (grouped from {n} chunks)")
        return cues, ""
    except Exception as chunk_exc:
        import traceback as _tb
        log(f"[AutoSu] pathumma cue chunking failed: {chunk_exc}\n{_tb.format_exc()[:2000]}")
        return [], f"pathumma cue chunking failed: {chunk_exc}"


def _extract_cues(input_video: Path, settings: AutoSuSettings, log: LogCallback) -> tuple[list[tuple[float, float, str]], str]:
    """Main transcription entry — picks Whisper or Pathumma based on settings."""
    try:
        import torch
    except Exception as exc:
        return [], f"python-torch not available: {exc}"
    from ...config import APP_DIR
    model_dir = APP_DIR / "models" / "whisper"
    model_dir.mkdir(parents=True, exist_ok=True)
    model_name = str(settings.model_name or "large").strip().lower() or "large"
    if model_name not in {"tiny", "base", "small", "medium", "large", "pathumma"}:
        model_name = "large"
    device = "cuda" if torch.cuda.is_available() else None
    if device is None:
        raise RuntimeError(
            "❌ Subtitle feature requires GPU. No CUDA detected. "
            "Set APP_SUBTITLE_PIPELINE_ENABLED=false to disable subtitle jobs, "
            "or run on a GPU-enabled server."
        )
    if model_name == "pathumma":
        return _extract_cues_pathumma(input_video, settings, device, log)
    model, was_cached = _get_whisper_model_cached(model_name, device, log)
    try:
        transcribe_kwargs: dict[str, Any] = {
            "word_timestamps": True,
            "verbose": False,
            "fp16": True,
        }
        if settings.language != "auto":
            transcribe_kwargs["language"] = settings.language
        result = model.transcribe(str(input_video), **transcribe_kwargs)
        segments = list(result.get('segments') or [])
        if not segments:
            return [], "whisper produced no segments"
        detected_language = str(result.get("language") or settings.language or "").strip().lower()
        prefer_segment_cues = (settings.language == "th") or detected_language.startswith("th")
        log(
            "[AutoSu] subtitle timing mode="
            f"{'segment' if prefer_segment_cues else 'word'} "
            f"(lang={detected_language or 'unknown'})"
        )
        cues: list[tuple[float, float, str]] = []
        karaoke_enabled = _is_karaoke_template(settings)
        max_words = max(1, int(settings.max_words_per_line or 4))
        if karaoke_enabled:
            max_words = min(3, max_words)
            log(f"[AutoSu] karaoke_highlight enabled: ASS \\kf, max_units_per_line={max_words}")
        for seg in segments:
            words = list(seg.get("words") or [])
            if words and not prefer_segment_cues:
                if karaoke_enabled:
                    cues.extend(_wrap_words_karaoke(words, max_words_per_line=max_words))
                else:
                    cues.extend(_wrap_words(words, max_words_per_line=max_words))
                continue
            start = float(seg.get("start") or 0.0)
            end = float(seg.get("end") or start + 1.0)
            text = _normalize_text(seg.get("text"))
            if text:
                if prefer_segment_cues:
                    chunks = _thai_segment_chunks(text, settings=settings, log=log)
                    if karaoke_enabled:
                        cues.extend(
                            _timed_split_segment_karaoke(
                                start, max(end, start + 0.2), chunks, max_units_per_line=max_words,
                            )
                        )
                    else:
                        cues.extend(_timed_split_segment(start, max(end, start + 0.2), chunks))
                else:
                    if karaoke_enabled:
                        tokens = [_normalize_text(t) for t in text.split() if _normalize_text(t)]
                        parts: list[tuple[float, float, str]] = []
                        if tokens:
                            duration = max(0.2, float(end) - float(start))
                            slot = duration / max(1, len(tokens))
                            cur = float(start)
                            for idx, token in enumerate(tokens):
                                next_t = float(end) if idx == len(tokens) - 1 else cur + slot
                                next_t = max(next_t, cur + 0.05)
                                parts.append((cur, next_t, token))
                                cur = next_t
                        if parts:
                            cues.extend(
                                (
                                    parts[idx][0],
                                    max(parts[min(idx + max_words - 1, len(parts) - 1)][1], parts[idx][0] + 0.2),
                                    _ass_raw_text(_karaoke_ass_text(parts[idx : idx + max_words], separator=" ")),
                                )
                                for idx in range(0, len(parts), max_words)
                            )
                        else:
                            cues.append((start, max(end, start + 0.2), text))
                    else:
                        cues.append((start, max(end, start + 0.2), text))
        if settings.speech_check_before_burn and not cues:
            return [], "speech check failed: no usable cues"
        return cues, ""
    finally:
        try:
            import gc as _gc
            _gc.collect()
        except Exception:
            pass
        if device == "cuda":
            try:
                import torch as _torch
                _torch.cuda.empty_cache()
            except Exception:
                pass
            try:
                import torch as _torch
                ipc_collect = getattr(_torch.cuda, "ipc_collect", None)
                if callable(ipc_collect):
                    ipc_collect()
            except Exception:
                pass
