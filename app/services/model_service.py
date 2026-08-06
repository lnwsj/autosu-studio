"""Read-only subtitle model capability checks shared by API and readiness."""
from __future__ import annotations

import importlib.util

from ..config import settings


_CHECKPOINT_NAMES: dict[str, tuple[str, ...]] = {
    "tiny": ("tiny.pt",),
    "base": ("base.pt",),
    "small": ("small.pt",),
    "medium": ("medium.pt",),
    "large": ("large-v3.pt", "large-v2.pt", "large.pt"),
}


def available_model_names() -> list[str]:
    """Return installed and explicitly exposed models without revealing paths."""
    available: list[str] = []
    if importlib.util.find_spec("torch") is not None and importlib.util.find_spec("whisper") is not None:
        root = settings.whisper_models_dir
        for name, filenames in _CHECKPOINT_NAMES.items():
            if any((root / filename).is_file() for filename in filenames):
                available.append(name)
    pathumma_root = settings.pathumma_models_dir
    if (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
        and pathumma_root.is_dir()
        and (pathumma_root / "config.json").is_file()
        and any(pathumma_root.glob("*.safetensors"))
    ):
        available.append("pathumma")
    allowed = settings.subtitle_model_allowlist_list
    if allowed == ["*"]:
        return available
    return [name for name in available if name in allowed]


def configured_model_ready() -> bool:
    """Confirm the configured default checkpoint and CUDA runtime are usable."""
    configured = str(settings.whisper_model or "large").strip().lower()
    if configured not in available_model_names():
        return False
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


__all__ = ["available_model_names", "configured_model_ready"]
