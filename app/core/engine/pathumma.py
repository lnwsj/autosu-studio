"""AutoSu engine — Pathumma (NECTEC Thai Whisper) caching + transcribe.

Pathumma is a Thai-specialized Whisper large-v3 from NECTEC. Same quality
on Thai, half the VRAM (FP16: 1.5GB vs Whisper large 5.3GB).

Public:
- _pathumma_release_cached_models — drop cached models
- _get_pathumma_model_cached — load + cache a Pathumma model
- _pathumma_transcribe — full transcribe pipeline
"""
from __future__ import annotations

import gc
import time
from pathlib import Path
from typing import Any

from ._common import LogCallback, _env_flag

_PATHUMMA_MODEL_CACHE: dict[str, tuple[Any, Any, float]] = {}


def _pathumma_release_cached_models(keys: list[str], *, log: LogCallback, reason: str) -> int:
    keys = [key for key in keys if key in _PATHUMMA_MODEL_CACHE]
    if not keys:
        return 0
    try:
        import torch as _torch  # type: ignore
    except Exception:
        _torch = None
    released = 0
    for key in keys:
        entry = _PATHUMMA_MODEL_CACHE.pop(key, None)
        if entry is None:
            continue
        model, proc, _ = entry
        try:
            del model, proc
        except Exception:
            pass
        released += 1
    gc.collect()
    if _torch is not None and _torch.cuda.is_available():
        _torch.cuda.empty_cache()
    log(f"[AutoSu] released {released} Pathumma model(s): {reason}")
    return released


def _get_pathumma_model_cached(model_dir: str, device: str, log: LogCallback) -> tuple[Any, Any, bool]:
    """Return (model, processor, is_loaded). Cached across calls."""
    import os as _os
    int8 = _env_flag("AUTOSU_PATHUMMA_INT8", "0")
    key = f"pathumma@{model_dir}@{device}@int8={int(int8)}"
    cur = _PATHUMMA_MODEL_CACHE.get(key)
    if cur is not None:
        model, proc, _ = cur
        _PATHUMMA_MODEL_CACHE[key] = (model, proc, time.monotonic())
        return model, proc, False
    log(f"[AutoSu] loading Pathumma (NECTEC Thai Whisper) device={device} int8={int8}...")
    t0 = time.monotonic()
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor  # type: ignore
    if int8:
        from transformers import BitsAndBytesConfig  # type: ignore
        bnb = BitsAndBytesConfig(load_in_8bit=True)
        model = AutoModelForSpeechSeq2Seq.from_pretrained(
            model_dir, quantization_config=bnb, device_map="auto"
        )
        proc_dtype = _os.environ.get("AUTOSU_PATHUMMA_DTYPE", "bfloat16")
    else:
        import torch as _torch
        model = AutoModelForSpeechSeq2Seq.from_pretrained(
            model_dir, torch_dtype=_torch.float16
        )
        model.to(device)
        proc_dtype = "float16"
    processor = AutoProcessor.from_pretrained(model_dir)
    dt = time.monotonic() - t0
    # === transformers 5.x compat: set required generation_config fields ===
    # The model loads with an empty GenerationConfig, so we must populate
    # the whisper-specific fields (no_timestamps_token_id, task_to_id,
    # lang_to_id) before calling generate() with return_timestamps=True.
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(model_dir)
        no_ts_id = tok.convert_tokens_to_ids("<|notimestamps|>")
        transcribe_id = tok.convert_tokens_to_ids("<|transcribe|>")
        translate_id = tok.convert_tokens_to_ids("<|translate|>")
        th_id = tok.convert_tokens_to_ids("<|th|>")
        en_id = tok.convert_tokens_to_ids("<|en|>")
    except Exception as _e:
        # Fallback to known good values for whisper-large-v3 / Pathumma
        no_ts_id, transcribe_id, translate_id = 50364, 50360, 50359
        th_id, en_id = 50289, 50259
    gc = model.generation_config
    gc.no_timestamps_token_id = no_ts_id
    gc.task_to_id = {"transcribe": transcribe_id, "translate": translate_id}
    # Use full language names (whisper's TO_LANGUAGE_CODE expects these)
    gc.lang_to_id = {"thai": th_id, "english": en_id, "th": th_id, "en": en_id}

    _PATHUMMA_MODEL_CACHE[key] = (model, processor, time.monotonic())
    log(f"[AutoSu] AI loaded Pathumma model={model_dir} dtype={proc_dtype} in {dt:.1f}s")
    return model, processor, True


def _pathumma_transcribe(
    input_path: Path,
    *,
    model_dir: str = "/opt/autosu-studio/models/pathumma",
    device: str | None = None,
    language: str = "th",
    log: LogCallback = lambda m: None,
) -> list[tuple[float, float, str]]:
    """Transcribe with Pathumma. Returns list of (start, end, text).

    language: full whisper language name (e.g. "thai", "english") or short code ("th", "en")
    """
    import torch as _torch
    if device is None:
        device = "cuda" if _torch.cuda.is_available() else "cpu"
    model, processor, _ = _get_pathumma_model_cached(model_dir, device, log)
    int8 = _env_flag("AUTOSU_PATHUMMA_INT8", "0")
    # Load audio
    import numpy as np
    try:
        import soundfile as _sf  # type: ignore
        audio, sr = _sf.read(str(input_path))
    except Exception:
        import subprocess
        cmd = ["ffmpeg", "-nostdin", "-i", str(input_path),
               "-f", "s16le", "-ac", "1", "-ar", "16000", "-"]
        out = subprocess.run(cmd, capture_output=True, timeout=300)
        audio = np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        sr = 16000
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        target_len = int(len(audio) * 16000 / sr)
        audio = np.interp(
            np.linspace(0, len(audio), target_len, endpoint=False),
            np.arange(len(audio)),
            audio,
        ).astype(np.float32)
        sr = 16000
    if int8:
        input_dtype = _torch.bfloat16
    else:
        input_dtype = _torch.float16
    inputs = processor.feature_extractor(
        audio, sampling_rate=sr, return_tensors="pt"
    )
    input_features = inputs.input_features.to(device, dtype=input_dtype)
    t0 = time.monotonic()
    # transformers 5.x: pass task and language (full name, not token) to generate()
    lang = "thai" if language in ("th", "auto", "", "thai") else language
    if lang == "en":
        lang = "english"
    with _torch.no_grad():
        gen = model.generate(
            input_features,
            max_new_tokens=440,
            return_timestamps=True,
            task="transcribe",
            language=lang,
        )
    text = processor.batch_decode(gen, skip_special_tokens=True)[0]
    dt = time.monotonic() - t0
    cues: list[tuple[float, float, str]] = []
    try:
        chunks = processor.tokenizer.decode(gen[0], output_offsets=True)
        offsets = chunks.get("offsets", []) if isinstance(chunks, dict) else []
        tokens = chunks.get("text", "") if isinstance(chunks, dict) else text
        if offsets and len(offsets) >= 2:
            import re
            words = re.findall(r"\S+", tokens)
            n = len(words)
            tps = 0.0
            dur_estimate = float(len(audio) / sr)
            for i, w in enumerate(words):
                seg_start = (i / max(1, n)) * dur_estimate
                seg_end = ((i + 1) / max(1, n)) * dur_estimate
                cues.append((seg_start, seg_end, w))
    except Exception:
        cues = [(0.0, float(len(audio) / sr), text)]
    if not cues:
        cues = [(0.0, float(len(audio) / sr), text)]
    log(f"[AutoSu] AI done in {dt:.1f}s len={len(text)} cues={len(cues)}")
    return cues
