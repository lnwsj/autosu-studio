"""Backward-compat shim — use ``app.core.normalize.settings`` instead."""
from .normalize.settings import (
    NormalizeSettings,
    load_normalize_settings,
    save_normalize_settings,
)

__all__ = ["NormalizeSettings", "load_normalize_settings", "save_normalize_settings"]
