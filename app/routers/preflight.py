"""Preflight system check — Sprint 2 feature.

Endpoint: GET /api/preflight
Returns current system resources (VRAM, RAM, disk) and warnings about
configurations that might be slow or fail.

Auth: required (any user). Used by the New Job page to show warnings
before the user clicks "Start Processing".
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..config import DATA_DIR


logger = logging.getLogger("autosu.preflight")
router = APIRouter(prefix="/api/preflight", tags=["preflight"])

# Whisper model approximate VRAM requirements (in MB) — actual usage may vary
WHISPER_VRAM_MB = {
    "tiny": 400,
    "base": 800,
    "small": 1500,
    "medium": 3000,
    "large": 4500,
    "large-v2": 4500,
    "large-v3": 4500,
    # Sprint 4: Pathumma (Thai-specialized Whisper large-v3, HF transformers fp16)
    # 1.55B params, ~2.3GB VRAM, same speed (RTF 0.27x)
    "pathumma": 2300,
}


def _read_meminfo() -> dict[str, int]:
    """Read /proc/meminfo for system RAM stats."""
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if ":" in line:
                    key, val = line.split(":", 1)
                    val = val.strip().split()[0]  # kB
                    info[key] = int(val) * 1024  # bytes
    except Exception:
        pass
    return info


def _read_nvidia_smi() -> dict[str, Any] | None:
    """Run nvidia-smi and parse VRAM stats. Returns None if no GPU."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return None
        line = result.stdout.strip().split("\n")[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            return None
        return {
            "name": parts[0],
            "total_mb": int(parts[1]),
            "used_mb": int(parts[2]),
            "free_mb": int(parts[3]),
            "util_pct": int(parts[4]),
        }
    except Exception:
        return None


def _estimate_burn_seconds(input_size_bytes: int, duration_sec: float) -> float:
    """Rough estimate of burn time (in addition to whisper)."""
    # ~1.5x real-time for libx264 ultrafast on a typical job
    return duration_sec * 1.5 if duration_sec > 0 else 30.0


@router.get("")
def preflight(_: Annotated[dict, Depends(get_current_user)]) -> dict[str, Any]:
    """Return current system state and any warnings for the requested config."""
    # System resources
    meminfo = _read_meminfo()
    total_ram_mb = meminfo.get("MemTotal", 0) // (1024 * 1024)
    avail_ram_mb = meminfo.get("MemAvailable", 0) // (1024 * 1024)
    gpu = _read_nvidia_smi()
    vram_total_mb = gpu["total_mb"] if gpu else 0
    vram_free_mb = gpu["free_mb"] if gpu else 0
    vram_used_mb = gpu["used_mb"] if gpu else 0
    # Disk
    try:
        du = shutil.disk_usage(DATA_DIR)
        disk_total_gb = du.total // (1024 ** 3)
        disk_free_gb = du.free // (1024 ** 3)
    except Exception:
        disk_total_gb = 0
        disk_free_gb = 0
    # CPU count
    cpu_count = os.cpu_count() or 1
    return {
        "system": {
            "ram_total_mb": total_ram_mb,
            "ram_available_mb": avail_ram_mb,
            "vram_total_mb": vram_total_mb,
            "vram_free_mb": vram_free_mb,
            "vram_used_mb": vram_used_mb,
            "gpu_name": gpu["name"] if gpu else None,
            "gpu_util_pct": gpu["util_pct"] if gpu else None,
            "cpu_count": cpu_count,
            "disk_total_gb": disk_total_gb,
            "disk_free_gb": disk_free_gb,
        },
        "whisper_vram_mb": WHISPER_VRAM_MB,
    }


@router.post("/warn")
def preflight_warn(
    payload: dict[str, Any],
    _: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    """Given a planned job config, return warnings about potential issues.

    Request body:
      {
        "model_name": "large",
        "file_size_bytes": 50000000,
        "duration_sec": 27,
        "ai_spellfix": true
      }
    """
    model_name = str(payload.get("model_name") or "large").lower()
    file_size_bytes = int(payload.get("file_size_bytes") or 0)
    duration_sec = float(payload.get("duration_sec") or 0)
    ai_spellfix = bool(payload.get("ai_spellfix", True))
    # System
    meminfo = _read_meminfo()
    total_ram_mb = meminfo.get("MemTotal", 0) // (1024 * 1024)
    avail_ram_mb = meminfo.get("MemAvailable", 0) // (1024 * 1024)
    gpu = _read_nvidia_smi()
    vram_free_mb = gpu["free_mb"] if gpu else 0
    du = shutil.disk_usage(DATA_DIR)
    disk_free_gb = du.free // (1024 ** 3)
    # Estimates
    model_vram = WHISPER_VRAM_MB.get(model_name, 4500)
    est_transcribe_sec = duration_sec * 2.5  # ~2.5x real-time for whisper
    est_spellfix_sec = duration_sec * 1.5 if ai_spellfix else 0
    est_burn_sec = _estimate_burn_seconds(file_size_bytes, duration_sec)
    est_total_sec = est_transcribe_sec + est_spellfix_sec + est_burn_sec
    warnings: list[dict[str, str]] = []
    if vram_free_mb > 0 and model_vram > vram_free_mb:
        warnings.append({
            "level": "error",
            "code": "vram_insufficient",
            "message": f"Whisper '{model_name}' needs ~{model_vram}MB VRAM but only {vram_free_mb}MB free. "
                       f"Use a smaller model (e.g. 'small' or 'medium') or wait for other jobs to finish.",
        })
    elif vram_free_mb > 0 and model_vram * 1.3 > vram_free_mb:
        warnings.append({
            "level": "warn",
            "code": "vram_tight",
            "message": f"Whisper '{model_name}' will use ~{model_vram}MB VRAM with only {vram_free_mb}MB free. "
                       f"Consider 'small' or 'medium' for safety.",
        })
    if file_size_bytes > 500_000_000 and model_name in ("large", "large-v2", "large-v3"):
        warnings.append({
            "level": "warn",
            "code": "slow_large_file",
            "message": f"Large file ({file_size_bytes // 1024 // 1024}MB) with '{model_name}' model will take ~{int(est_total_sec // 60)} min. "
                       f"Use 'small' or 'medium' for 2-3× speedup.",
        })
    if duration_sec > 1800 and ai_spellfix:
        warnings.append({
            "level": "info",
            "code": "long_with_spellfix",
            "message": f"Long video ({int(duration_sec // 60)} min) with AI spellfix may take {int(est_total_sec // 60)}-{int(est_total_sec // 60) + 5} min. "
                       f"Disable spellfix in settings to skip ~{int(est_spellfix_sec // 60)} min.",
        })
    if disk_free_gb < 5:
        warnings.append({
            "level": "error",
            "code": "disk_low",
            "message": f"Only {disk_free_gb}GB disk free. Need at least 5GB for output.",
        })
    elif disk_free_gb < 10:
        warnings.append({
            "level": "warn",
            "code": "disk_tight",
            "message": f"Only {disk_free_gb}GB disk free. Large videos may fill it up.",
        })
    if avail_ram_mb < 2000 and not gpu:
        warnings.append({
            "level": "warn",
            "code": "low_ram_no_gpu",
            "message": f"Only {avail_ram_mb}MB RAM and no GPU. Whisper will be slow. Use 'tiny' or 'base' model.",
        })
    return {
        "warnings": warnings,
        "estimates": {
            "transcribe_sec": int(est_transcribe_sec),
            "spellfix_sec": int(est_spellfix_sec),
            "burn_sec": int(est_burn_sec),
            "total_sec": int(est_total_sec),
        },
        "model": {
            "name": model_name,
            "vram_mb": model_vram,
        },
        "vram_free_mb": vram_free_mb,
    }
