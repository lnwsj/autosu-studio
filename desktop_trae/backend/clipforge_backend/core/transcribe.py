"""faster-whisper wrapper — model loader + transcribe."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class Cue:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return {"start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}


class WhisperEngine:
    """Lazy-loaded faster-whisper model holder."""

    _SUPPORTED = {"tiny", "base", "small", "medium", "large-v3", "large"}

    def __init__(self, model_name: str = "small", compute_type: str = "auto",
                 models_dir: str | None = None, device: str = "auto"):
        if model_name not in self._SUPPORTED:
            raise ValueError(f"unsupported model: {model_name}")
        self.model_name = model_name
        self.compute_type = compute_type
        self.models_dir = models_dir
        self.device = device
        self._model = None

    def _ensure_loaded(self):
        if self._model is not None:
            return self._model
        from faster_whisper import WhisperModel
        base_kwargs: dict = {}
        if self.models_dir:
            base_kwargs["download_root"] = str(self.models_dir)

        # Decide compute_type + device. We try GPU first, fall back to CPU
        # if CUDA libraries are missing at runtime (common on Windows boxes
        # where torch.cuda.is_available() returns True but cublas isn't on PATH).
        user_compute = self.compute_type
        user_device = self.device
        attempts: list[tuple[str, str]] = []
        if user_compute and user_compute != "auto":
            attempts.append((user_device or "auto", user_compute))
        else:
            if self._gpu_available():
                attempts.append(("cuda", "float16"))
            attempts.append(("cpu", "int8"))

        last_err: str = ""
        for device, compute in attempts:
            kw = dict(base_kwargs)
            kw["compute_type"] = compute
            if device and device != "auto":
                kw["device"] = device
            try:
                logger.info("loading whisper model=%s device=%s compute=%s",
                            self.model_name, kw.get("device", "auto"), compute)
                self._model = WhisperModel(self.model_name, **kw)
                return self._model
            except Exception as e:
                last_err = str(e)
                logger.warning("whisper load failed device=%s compute=%s: %s — retrying",
                               device, compute, e)
                continue
        raise RuntimeError(f"unable to load whisper model {self.model_name}: {last_err}")

    @staticmethod
    def _gpu_available() -> bool:
        try:
            import torch
            return bool(torch.cuda.is_available())
        except Exception:
            return False

    def transcribe(
        self,
        audio_path: str,
        language: str = "th",
        progress: Callable[[float, str], None] | None = None,
    ) -> list[Cue]:
        model = self._ensure_loaded()
        segments, info = model.transcribe(
            audio_path,
            language=language if language else None,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
        )
        cues: list[Cue] = []
        total = float(getattr(info, "duration", 0.0)) or 0.0
        for seg in segments:
            text = (seg.text or "").strip()
            if not text:
                continue
            cues.append(Cue(start=float(seg.start), end=float(seg.end), text=text))
            if progress and total > 0:
                pct = min(0.99, max(0.0, float(seg.end) / total))
                progress(pct, f"transcribed up to {seg.end:.1f}s")
        if progress:
            progress(1.0, "transcription complete")
        return cues


_engine_singleton: WhisperEngine | None = None


def get_engine(model_name: str, compute_type: str = "auto",
               models_dir: str | None = None) -> WhisperEngine:
    global _engine_singleton
    if _engine_singleton is None or _engine_singleton.model_name != model_name:
        _engine_singleton = WhisperEngine(
            model_name=model_name,
            compute_type=compute_type,
            models_dir=models_dir,
        )
    return _engine_singleton
