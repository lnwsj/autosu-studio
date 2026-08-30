from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
import subprocess
from pathlib import Path
from typing import Any, Callable
from urllib import error as urlerror
from urllib import request as urlrequest

from ..config import APP_DIR, FORCED_VIDEO_ENCODER  # noqa: F401  (kept for engine compatibility)
from .autosu_settings import (
    AUTOSU_FIXED_SUBTITLE_TEMPLATE_IDS,
    AUTOSU_RANDOM_TEMPLATE_ID,
    AUTOSU_SUBTITLE_TEMPLATE_IDS,
    AutoSuSettings,
)

# ---------------------------------------------------------------------------
# Log redaction — never leak upstream AI provider / model names to UI/logs.
# The engine exposes a clean `mode=accuracy|speed|auto` API and replaces
# every internal reference (Pathumma, Whisper large-v3, M3, MiniMax,
# "minimax spell-fix", env vars) with a neutral term.
# ---------------------------------------------------------------------------
_INTERNAL_NAME_REPLACEMENTS = (
    # upstream model names → engine terms
    ("Pathumma-whisper-th-large-v3", "accuracy-mode engine weights"),
    ("Pathumma (NECTEC)", "accuracy-mode engine"),
    ("Pathumma weights", "accuracy-mode engine weights"),
    ("Pathumma model dir", "accuracy-mode engine dir"),
    ("Pathumma weights", "accuracy-mode weights"),
    ("Pathumma", "accuracy-mode engine"),
    ("whisper medium", "fast-mode engine"),
    ("Whisper medium", "fast-mode engine"),
    ("whisper-large-v3", "accuracy-mode engine"),
    ("Whisper large-v3", "accuracy-mode engine"),
    ("openai-whisper", "audio engine"),
    ("openai/whisper", "audio engine"),
    ("HF transformers", "audio engine"),
    ("whisper model", "audio engine"),
    ("whisper large", "audio engine"),
    ("openai whisper", "audio engine"),
    ("MiniMax-M3", "AI polish"),
    ("minimax-M3", "AI polish"),
    ("MINIMAX-MODEL", "AI-POLISH-MODEL"),
    ("MINIMAX-BASE-URL", "AI-POLISH-BASE-URL"),
    ("MINIMAX_API_KEY", "AI_POLISH_KEY"),
    ("minimax_api_key", "AI_POLISH_KEY"),
    ("AUTOSU_MINIMAX_", "AUTOSU_AI_POLISH_"),
    ("minimax spell-fix", "AI polish"),
    ("minimax spellfix", "AI polish"),
    ("minimax spell", "AI polish"),
    ("minimax-M3", "AI polish"),
    ("minimax.", "AI polish."),
    ("minimax", "AI polish"),
    ("M3 (MiniMax)", "AI polish"),
    ("M3 model", "AI polish"),
    ("M3 API", "AI polish API"),
    ("M3 ", "AI polish "),
    ("M3-", "AI-polish-"),
    ("M3,", "AI polish,"),
    ("M3.", "AI polish."),
    ("M3)", "AI polish)"),
    (" M3 ", " AI polish "),
    ("M3\n", "AI polish\n"),
    ("'M3'", "'AI polish'"),
    ("(M3", "(AI polish"),
)


def _redact_log_text(text: str) -> str:
    if not text:
        return text
    out = text
    for bad, good in _INTERNAL_NAME_REPLACEMENTS:
        out = out.replace(bad, good)
    return out


def make_redacting_log(inner: LogCallback) -> LogCallback:
    """Wrap a LogCallback so engine-internal AI names never reach the UI/logs."""
    def _wrap(msg: str) -> None:
        inner(_redact_log_text(msg))
    return _wrap

try:
    from app_new_refacter.utils.ffmpeg import get_ffmpeg_path, run_cmd as _run_ffmpeg_cmd
except Exception:  # pragma: no cover
    def get_ffmpeg_path() -> str:  # type: ignore[no-redef]
        return "ffmpeg"

    def _run_ffmpeg_cmd(cmd: list, log_func=None, cwd=None, cancel_check=None) -> tuple[bool, str]:  # type: ignore[no-redef]
        """Run ffmpeg with timeout + cancel check.

        Strategy: use subprocess.run with a long timeout. If cancel fires
        during execution, we send SIGKILL to the process group from a
        watcher thread that polls cancel_check every 0.5s.
        """
        import threading as _thr
        import os as _os
        import signal as _sig

        timeout_sec = float(os.getenv("APP_AUTOSU_FFMPEG_TIMEOUT_SEC", "3600") or 3600)
        cancelled_early = False
        result_holder: dict[str, Any] = {}

        def _runner():
            try:
                # M6: use Popen (not run) so we can kill the child process on
                # cancel. start_new_session=True makes the child its own
                # process group leader on Linux so killpg() works cleanly.
                popen_kwargs = dict(
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    cwd=str(cwd) if cwd else None,
                    start_new_session=True,
                )
                if os.name == "nt":
                    popen_kwargs["creationflags"] = getattr(
                        subprocess, "CREATE_NO_WINDOW", 0
                    )
                proc = subprocess.Popen(cmd, **popen_kwargs)
                result_holder["pid"] = proc.pid
                try:
                    stdout, _ = proc.communicate(timeout=timeout_sec)
                except subprocess.TimeoutExpired as te:
                    # Cancel the runaway child so the next iteration isn't
                    # blocked by a zombie ffmpeg.
                    try:
                        if os.name == "nt":
                            subprocess.run(
                                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                capture_output=True, text=True, timeout=5,
                            )
                        else:
                            try:
                                import signal as _s
                                os.killpg(proc.pid, _s.SIGKILL)
                            except (ProcessLookupError, PermissionError):
                                pass
                    except Exception:
                        pass
                    stdout = (te.stdout.decode("utf-8", "ignore")
                              if isinstance(te.stdout, bytes) else (te.stdout or ""))
                    # Mimic subprocess.TimeoutExpired shape used below.
                    class _T:
                        def __init__(self, out):
                            self.stdout = out
                    result_holder["r"] = _T(stdout)
                    result_holder["timeout"] = True
                    return
                # Normal completion
                class _R:
                    def __init__(self, rc, out):
                        self.returncode = rc
                        self.stdout = out
                result_holder["r"] = _R(proc.returncode, stdout)
            except Exception as exc:
                result_holder["exc"] = exc

        t = _thr.Thread(target=_runner, daemon=True)
        t.start()
        # Poll for cancel
        slice_sec = 0.5
        while t.is_alive():
            t.join(timeout=slice_sec)
            if cancel_check and cancel_check():
                cancelled_early = True
                # Kill the running ffmpeg process. M6 fix: use SIGTERM
                # first (graceful), then SIGKILL after 1s. Use start_new_session
                # + killpg on Linux (frmpeg.py was already fixed to start the
                # child in its own process group).
                try:
                    if _os.name == "nt":
                        # Windows: taskkill /F /T kills the process tree.
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(result_holder.get("pid", 0))],
                            capture_output=True, text=True, timeout=5,
                        )
                    else:
                        pid = result_holder.get("pid", 0)
                        if pid > 0:
                            try:
                                _os.killpg(pid, _sig.SIGTERM)
                            except (ProcessLookupError, PermissionError):
                                pass
                            # Give it 1s to clean up, then SIGKILL.
                            import time as _t
                            _t.sleep(1.0)
                            try:
                                _os.killpg(pid, _sig.SIGKILL)
                            except (ProcessLookupError, PermissionError):
                                pass
                except Exception:
                    pass
                t.join(timeout=10)
                break

        r = result_holder.get("r")
        if r is not None:
            return r.returncode == 0 and not cancelled_early, str(r.stdout or "")
        if result_holder.get("timeout"):
            return False, f"[ffmpeg] timeout after {timeout_sec:.0f}s\n{(result_holder.get('out') or '')[-1500:]}"
        if result_holder.get("exc"):
            return False, f"[ffmpeg] exception: {result_holder['exc']}"
        return (not cancelled_early), ""


LogCallback = Callable[[str], None]
CancelCheck = Callable[[], bool]


def _noop(_message: str) -> None:
    return None


def _cancel_false() -> bool:
    return False


def _env_flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        return int(raw)
    except Exception:
        return int(default)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default)).strip()
    try:
        return float(raw)
    except Exception:
        return float(default)


_ENCODER_SUPPORT_CACHE: dict[tuple[str, str], bool] = {}

# ----------------------------------------------------------------------------
# Whisper model singleton + LRU idle-unload (memory-leak fix 2026-06-11)
# Caches loaded whisper models across requests so we don't re-load 3 GB on
# every transcription. Unloads after N seconds idle to free VRAM.
# ----------------------------------------------------------------------------
_WHISPER_MODEL_CACHE: dict[str, tuple[Any, float]] = {}
_WHISPER_LAST_SWEEP_MONOTONIC: float = 0.0


def _whisper_idle_unload_seconds() -> float:
    """Seconds of idle before a cached whisper model is unloaded (env-driven)."""
    return _env_float("APP_WHISPER_IDLE_UNLOAD_SEC", 300.0)


def _whisper_sweep_interval_seconds() -> float:
    """Minimum seconds between sweeps (avoid overhead on every call)."""
    return _env_float("APP_WHISPER_SWEEP_INTERVAL_SEC", 30.0)


def _whisper_cache_max_models() -> int:
    """Hard cap cached Whisper models so model switching cannot stack VRAM."""
    return max(1, min(4, _env_int("APP_WHISPER_CACHE_MAX_MODELS", 1)))


def _whisper_unload_after_run_enabled() -> bool:
    """Unload Whisper cache after each AutoSu run by default to release VRAM."""
    return _env_flag("APP_WHISPER_UNLOAD_AFTER_RUN", "1")


def _whisper_cache_snapshot() -> dict[str, Any]:
    now = time.monotonic()
    return {
        "count": len(_WHISPER_MODEL_CACHE),
        "keys": sorted(_WHISPER_MODEL_CACHE.keys()),
        "max_models": _whisper_cache_max_models(),
        "unload_after_run": _whisper_unload_after_run_enabled(),
        "idle_unload_sec": _whisper_idle_unload_seconds(),
        "ages_sec": {
            key: round(max(0.0, now - last_used), 3)
            for key, (_model, last_used) in _WHISPER_MODEL_CACHE.items()
        },
    }


def _whisper_release_cached_models(keys: list[str], *, log: LogCallback, reason: str) -> int:
    keys = [key for key in keys if key in _WHISPER_MODEL_CACHE]
    if not keys:
        return 0
    try:
        import torch as _torch  # local import; only needed while unloading
    except Exception:
        _torch = None  # type: ignore[assignment]

    released = 0
    for key in keys:
        model, _ = _WHISPER_MODEL_CACHE.pop(key)
        try:
            if _torch is not None and hasattr(model, "cpu"):
                model.cpu()
        except Exception as exc:
            log(f"[AutoSu][WARN] whisper model cpu() failed key={key}: {exc}")
        try:
            del model
        except Exception as exc:
            log(f"[AutoSu][WARN] whisper model delete failed key={key}: {exc}")
        released += 1
        log(f"[AutoSu] whisper model unloaded reason={reason} key={key}")

    try:
        import gc as _gc

        _gc.collect()
    except Exception as exc:
        log(f"[AutoSu][WARN] gc.collect failed after whisper unload: {exc}")
    if _torch is not None:
        try:
            _torch.cuda.empty_cache()
        except Exception as exc:
            log(f"[AutoSu][WARN] torch.cuda.empty_cache failed: {exc}")
        if hasattr(_torch.cuda, "ipc_collect"):
            try:
                _torch.cuda.ipc_collect()
            except Exception as exc:
                log(f"[AutoSu][WARN] torch.cuda.ipc_collect failed: {exc}")
    return released


def autosu_release_all(*, log: LogCallback | None = None) -> dict[str, int]:
    """Public hook: release ALL whisper models + clear CUDA + gc.

    Returns a summary dict for logging.
    """
    log = log or _noop
    keys = list(_WHISPER_MODEL_CACHE.keys())
    released = _whisper_release_cached_models(keys, log=log, reason="manual")
    try:
        import gc as _gc
        _gc.collect()
    except Exception:
        pass
    try:
        import torch as _t
        if hasattr(_t, "cuda"):
            _t.cuda.empty_cache()
            if hasattr(_t.cuda, "ipc_collect"):
                _t.cuda.ipc_collect()
    except Exception:
        pass
    return {"whisper_released": released, "remaining_cached": len(_WHISPER_MODEL_CACHE)}


def get_memory_stats() -> dict[str, Any]:
    """Return current RAM + VRAM usage in MiB. Best-effort, no error."""
    out: dict[str, Any] = {"ram_used_mib": None, "ram_total_mib": None, "vram_used_mib": None, "vram_total_mib": None}
    # RAM
    try:
        import resource as _r
        ru = _r.getrusage(_r.RUSAGE_SELF)
        out["ram_used_mib"] = int(ru.ru_maxrss / 1024)  # KB -> MiB
    except Exception:
        pass
    try:
        with open("/proc/meminfo") as _f:
            for _line in _f:
                if _line.startswith("MemTotal:"):
                    out["ram_total_mib"] = int(_line.split()[1]) // 1024
                    break
    except Exception:
        pass
    # VRAM (NVIDIA)
    try:
        import subprocess as _sp
        _r = _sp.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if _r.returncode == 0:
            used, total = _r.stdout.strip().split(",")
            out["vram_used_mib"] = int(used.strip())
            out["vram_total_mib"] = int(total.strip())
    except Exception:
        pass
    return out


def _format_mem(stats: dict[str, Any]) -> str:
    parts = []
    if stats.get("ram_used_mib") is not None:
        parts.append(f"RAM {stats['ram_used_mib']}MiB")
    if stats.get("vram_used_mib") is not None:
        parts.append(f"VRAM {stats['vram_used_mib']}/{stats.get('vram_total_mib', '?')}MiB")
    return " | ".join(parts) if parts else "mem=?"


def _whisper_enforce_cache_limit(*, keep_key: str, log: LogCallback) -> int:
    overflow = len(_WHISPER_MODEL_CACHE) - _whisper_cache_max_models()
    if overflow <= 0:
        return 0
    candidates = sorted(
        (last_used, key)
        for key, (_model, last_used) in _WHISPER_MODEL_CACHE.items()
        if key != keep_key
    )
    release_keys = [key for _last_used, key in candidates[:overflow]]
    return _whisper_release_cached_models(release_keys, log=log, reason="cache-limit")


def _get_whisper_model_cached(model_name: str, device: str, log: LogCallback) -> tuple[Any, bool]:
    """Return cached whisper model if available, else load + cache.

    Returns (model, was_cached).
    """
    global _WHISPER_LAST_SWEEP_MONOTONIC
    key = f"{model_name}@{device}"
    now = time.monotonic()
    entry = _WHISPER_MODEL_CACHE.get(key)
    if entry is not None:
        cached_model, _ = entry
        _WHISPER_MODEL_CACHE[key] = (cached_model, now)
        return cached_model, True
    # Sweep before loading a new one to keep cache small.
    if now - _WHISPER_LAST_SWEEP_MONOTONIC >= _whisper_sweep_interval_seconds():
        _whisper_sweep_idle_models(now, log=log)
        _WHISPER_LAST_SWEEP_MONOTONIC = now
    log(f"[AutoSu] loading whisper model={model_name} device={device}")
    import whisper  # local import — module is heavy
    import torch  # local import — same reason
    if device == "cuda":
        # Critical: load to CPU first, cast to fp16, THEN move to GPU.
        # whisper.load_model(..., device='cuda') does checkpoint.to(cuda) and
        # model.to(cuda) in fp32 (~3GB for medium) — that fails on 4GB cards.
        # By going CPU -> half -> cuda we cut peak VRAM in half.
        model = whisper.load_model(
            model_name,
            device="cpu",
            download_root=str(APP_DIR / "models" / "whisper"),
        )
        try:
            model = model.half()
            log(f"[AutoSu] whisper model cast to fp16 before GPU move (saves ~1.5GB VRAM)")
        except Exception as cast_exc:
            log(f"[AutoSu][WARN] fp16 cast failed, staying fp32: {cast_exc}")
        model = model.to(device)
    else:
        model = whisper.load_model(
            model_name,
            device=device,
            download_root=str(APP_DIR / "models" / "whisper"),
        )
    _WHISPER_MODEL_CACHE[key] = (model, now)
    _whisper_enforce_cache_limit(keep_key=key, log=log)
    return model, False


# ----------------------------------------------------------------------------
# Pathumma (Thai-specialized Whisper large-v3 via HuggingFace transformers)
# Sprint 4: parallel cache to openai-whisper. Same pattern (cached + idle unload).
# ----------------------------------------------------------------------------
_PATHUMMA_MODEL_CACHE: dict[str, tuple[Any, float]] = {}
_PATHUMMA_LAST_SWEEP_MONOTONIC: float = 0.0


def _pathumma_release_cached_models(keys: list[str], *, log: LogCallback, reason: str) -> int:
    released = 0
    for key in keys:
        entry = _PATHUMMA_MODEL_CACHE.pop(key, None)
        if entry is None:
            continue
        model, _ = entry
        try:
            del model
        except Exception:
            pass
        released += 1
        log(f"[AutoSu] pathumma model unloaded reason={reason} key={key}")
    if released:
        try:
            import torch as _torch
            if _torch.cuda.is_available():
                _torch.cuda.empty_cache()
        except Exception:
            pass
        try:
            import gc as _gc
            _gc.collect()
        except Exception:
            pass
    return released


def _get_pathumma_model_cached(model_dir: str, device: str, log: LogCallback) -> tuple[Any, Any, bool]:
    """Return cached Pathumma (model, processor) tuple, else load + cache.

    Returns ((model, processor), was_cached).
    Pathumma uses HF transformers (not openai-whisper) — load with AutoModelForSpeechSeq2Seq.
    """
    global _PATHUMMA_LAST_SWEEP_MONOTONIC
    key = f"pathumma@{model_dir}@{device}"
    now = time.monotonic()
    entry = _PATHUMMA_MODEL_CACHE.get(key)
    if entry is not None:
        cached, _ = entry
        _PATHUMMA_MODEL_CACHE[key] = (cached, now)
        return cached, True
    log(f"[AutoSu] loading pathumma model dir={model_dir} device={device}")
    import torch  # local
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq
    processor = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        model_dir,
        device_map=device,
        torch_dtype=torch.float16,
    )
    model.eval()
    _PATHUMMA_MODEL_CACHE[key] = ((model, processor), now)
    log(f"[AutoSu] pathumma loaded ok ({sum(p.numel() for p in model.parameters())/1e9:.2f}B params)")
    return (model, processor), False


def _pathumma_transcribe(
    model,
    processor,
    audio_path: Path,
    language: str,
    log: LogCallback,
) -> dict[str, Any]:
    """Transcribe audio with Pathumma via HF transformers.

    Returns dict with 'segments' (list of {start, end, text, words?}) and 'language'.
    Mirrors openai-whisper's transcribe() return shape for engine compatibility.
    Uses forced_decoder_ids for Thai (avoids newer transformers validation issues).
    """
    import torch  # local
    import soundfile as _sf
    import librosa as _lib
    import subprocess as _sp
    import tempfile as _tmp
    import os as _os

    # Pathumma (HF transformers) cannot decode mp4/m4a directly.
    # Convert to 16kHz mono WAV first via ffmpeg.
    audio_path_str = str(audio_path)
    if not audio_path_str.lower().endswith((".wav", ".flac", ".ogg", ".mp3")):
        tmp_wav = _os.path.join(_tmp.gettempdir(), f"pathumma_{_os.getpid()}_{int(time.time())}.wav")
        ffmpeg_bin = _os.environ.get("AUTOSU_FFMPEG_BIN") or "ffmpeg"
        cmd_ff = [ffmpeg_bin, "-y", "-i", audio_path_str, "-ar", "16000", "-ac", "1", "-f", "wav", tmp_wav]
        log(f"[AutoSu] pathumma ffmpeg convert to {tmp_wav}")
        try:
            _sp.run(cmd_ff, check=True, capture_output=True, timeout=120)
            audio_path_str = tmp_wav
        except Exception as conv_exc:
            _stderr_tail = ""
            if hasattr(conv_exc, "stderr") and conv_exc.stderr:
                _stderr_tail = conv_exc.stderr.decode("utf-8", errors="replace")[-500:]
            return {"text": "", "language": language, "segments": [], "error": f"ffmpeg convert failed: {conv_exc}; stderr={_stderr_tail}"}

    audio, sr = _sf.read(audio_path_str)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        audio = _lib.resample(audio, orig_sr=sr, target_sr=16000)

    # Pad/trim to 30s chunks (Whisper limit)
    chunk_size = 16000 * 30
    if len(audio) > chunk_size:
        audio = audio[:chunk_size]

    input_features = processor.feature_extractor(
        audio, sampling_rate=16000, return_tensors="pt"
    ).input_features.to("cuda", dtype=torch.float16)

    # Build decoder prompt manually: <|startoftranscript|> <|th|> <|transcribe|> <|notimestamps|>
    # Pathumma's generation_config has forced_decoder_ids in some checkpoints; fall back to manual.
    tok = processor.tokenizer
    try:
        forced_decoder_ids = tok.get_decoder_prompt_ids(language=language or "th", task="transcribe")
    except Exception:
        forced_decoder_ids = None

    if forced_decoder_ids:
        # Set on generation_config (legacy path that still works in newer transformers)
        model.generation_config.forced_decoder_ids = forced_decoder_ids
        generate_kwargs: dict[str, Any] = {"max_new_tokens": 440}
    else:
        # Manual decoder_input_ids fallback
        start_id = tok.convert_tokens_to_ids("<|startoftranscript|>")
        lang_id = tok.convert_tokens_to_ids(f"<|{language or 'th'}|>")
        trans_id = tok.convert_tokens_to_ids("<|transcribe|>")
        no_ts_id = tok.convert_tokens_to_ids("<|notimestamps|>")
        decoder_input_ids = torch.tensor(
            [[start_id, lang_id, trans_id, no_ts_id]],
            dtype=torch.long,
            device="cuda",
        )
        generate_kwargs = {
            "decoder_input_ids": decoder_input_ids,
            "max_new_tokens": 440,
        }

    log(f"[AutoSu] pathumma transcribe audio={audio_path.name} dur={len(audio)/16000:.1f}s lang={language}")
    t0 = time.monotonic()
    with torch.no_grad():
        predicted_ids = model.generate(input_features, **generate_kwargs)
    elapsed = time.monotonic() - t0
    text = processor.batch_decode(predicted_ids, skip_special_tokens=True)[0].strip()
    log(f"[AutoSu] pathumma done in {elapsed:.1f}s len={len(text)}")

    # Pathumma doesn't return word_timestamps via this path — return segment-level
    # so engine can fall back to segment-level timing (same as Thai segment-mode).
    return {
        "text": text,
        "language": language or "th",
        "segments": [{"start": 0.0, "end": float(len(audio) / 16000), "text": text}],
        "model": "pathumma",
    }


def _whisper_sweep_idle_models(now: float, *, log: LogCallback) -> None:
    """Unload whisper models that have been idle past the threshold."""
    idle_sec = _whisper_idle_unload_seconds()
    if idle_sec <= 0:
        return  # 0 / negative = disabled (keep forever)
    stale: list[str] = []
    for key, (_model, last_used) in list(_WHISPER_MODEL_CACHE.items()):
        if now - last_used >= idle_sec:
            stale.append(key)
    if not stale:
        return
    _whisper_release_cached_models(stale, log=log, reason="idle")



def _normalize_encoder_name(value: Any) -> str:
    return str(value or "").strip().lower()


def _ffmpeg_supports_encoder(ffmpeg_exe: str, encoder: str) -> bool:
    token = _normalize_encoder_name(encoder)
    if not token:
        return False
    cache_key = (str(ffmpeg_exe), token)
    cached = _ENCODER_SUPPORT_CACHE.get(cache_key)
    if cached is not None:
        return bool(cached)
    try:
        result = subprocess.run(
            [str(ffmpeg_exe), "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=max(1.0, _env_float("APP_AUTOSU_FFMPEG_PROBE_TIMEOUT_SEC", 30.0)),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        text = str(result.stdout or "")
        ok = result.returncode == 0 and token in text
    except Exception:
        ok = False
    _ENCODER_SUPPORT_CACHE[cache_key] = bool(ok)
    return bool(ok)


def _resolve_autosu_encoder_chain(ffmpeg_exe: str) -> tuple[str, list[str]]:
    forced = _normalize_encoder_name(FORCED_VIDEO_ENCODER or os.getenv("APP_FORCE_VIDEO_ENCODER", ""))
    requested = forced or "h264_nvenc"
    chain: list[str] = []
    for candidate in [requested, "libx264"]:
        enc = _normalize_encoder_name(candidate)
        if not enc or enc in chain:
            continue
        if _ffmpeg_supports_encoder(ffmpeg_exe, enc):
            chain.append(enc)
    if not chain:
        chain = ["libx264"]
    return requested, chain


def _build_video_encode_args(encoder: str) -> list[str]:
    enc = _normalize_encoder_name(encoder)
    if enc == "h264_nvenc":
        return [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-cq",
            "19",
            "-b:v",
            "0",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
    ]


def _normalize_text(value: Any) -> str:
    text = str(value or "").strip()
    return " ".join(text.split())


def _sec_to_srt(seconds: float) -> str:
    ms = max(0, int(round(float(seconds) * 1000.0)))
    hh, rem = divmod(ms, 3_600_000)
    mm, rem = divmod(rem, 60_000)
    ss, msec = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{msec:03d}"


def _sec_to_ass(seconds: float) -> str:
    cs = max(0, int(round(float(seconds) * 100.0)))
    hh, rem = divmod(cs, 360000)
    mm, rem = divmod(rem, 6000)
    ss, csec = divmod(rem, 100)
    return f"{hh:d}:{mm:02d}:{ss:02d}.{csec:02d}"


def _to_ass_color(hex_value: str, alpha_percent: int = 0) -> str:
    raw = str(hex_value or "").strip()
    if raw.startswith("#"):
        raw = raw[1:]
    if len(raw) != 6:
        raw = "FFFFFF"
    rr = raw[0:2]
    gg = raw[2:4]
    bb = raw[4:6]
    alpha = max(0, min(100, int(alpha_percent)))
    aa = int(round(alpha * 255 / 100))
    return f"&H{aa:02X}{bb}{gg}{rr}&"


def _ffmpeg_filter_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:")


def _ffmpeg_escape_filter_value(text: str) -> str:
    value = str(text or "")
    value = value.replace("\\", "\\\\")
    value = value.replace("'", r"\'")
    value = value.replace(":", r"\:")
    value = value.replace(",", r"\,")
    value = value.replace("[", r"\[")
    value = value.replace("]", r"\]")
    value = value.replace(";", r"\;")
    value = value.replace("%", r"\%")
    return value


def _ass_escape_text(text: str) -> str:
    value = _normalize_text(text)
    value = value.replace("\\", r"\\")
    value = value.replace("{", r"\{")
    value = value.replace("}", r"\}")
    return value


_AUTOSU_ASS_RAW_PREFIX = "__AUTOSU_ASS_RAW__:"


def _is_karaoke_template(settings: AutoSuSettings) -> bool:
    template_id = str(getattr(settings, "subtitle_template_id", "") or "").strip().lower().replace("-", "_")
    return template_id in {"karaoke_highlight", AUTOSU_RANDOM_TEMPLATE_ID}


def _ass_raw_text(value: str) -> str:
    return f"{_AUTOSU_ASS_RAW_PREFIX}{value}"


def _is_ass_raw_text(value: str) -> bool:
    return str(value or "").startswith(_AUTOSU_ASS_RAW_PREFIX)


def _strip_ass_raw_prefix(value: str) -> str:
    return str(value or "")[len(_AUTOSU_ASS_RAW_PREFIX) :]


def _karaoke_duration_cs(start: float, end: float, fallback_cs: int = 20) -> int:
    try:
        duration_cs = int(round(max(0.01, float(end) - float(start)) * 100.0))
    except Exception:
        duration_cs = fallback_cs
    return max(1, min(600, duration_cs))


def _karaoke_ass_text(parts: list[tuple[float, float, str]], separator: str = "") -> str:
    rendered: list[str] = []
    for idx, (start, end, raw_text) in enumerate(parts):
        text = _ass_escape_text(raw_text)
        if not text:
            continue
        if idx > 0 and separator:
            rendered.append(separator)
        rendered.append(r"{\kf" + str(_karaoke_duration_cs(start, end)) + "}" + text)
    return "".join(rendered)


def _normalize_runner_template_id(value: Any) -> str:
    template_id = str(value or "default").strip().lower().replace("-", "_")
    return template_id if template_id in AUTOSU_SUBTITLE_TEMPLATE_IDS else "default"


def _random_template_seed(input_video: Path | None, settings: AutoSuSettings) -> tuple[int, str]:
    parts = [
        str(getattr(settings, "subtitle_template_id", "") or ""),
        str(time.time_ns()),
    ]
    if input_video is not None:
        try:
            stat = input_video.stat()
            parts.extend([input_video.name, str(stat.st_mtime_ns), str(stat.st_size)])
        except Exception:
            parts.append(str(input_video))
    digest = hashlib.sha256("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()
    return int(digest[:16], 16), digest[:12]


def _subtitle_template_style(settings: AutoSuSettings, input_video: Path | None = None) -> dict[str, Any]:
    requested_template_id = _normalize_runner_template_id(getattr(settings, "subtitle_template_id", "default"))
    base_size = max(18, min(160, int(settings.font_size or 44)))
    presets: dict[str, dict[str, Any]] = {
        "default": {},
        "outline": {
            "outline_size": 4,
            "shadow_size": 2,
            "bold": 1,
        },
        "yellow_pop": {
            "primary": _to_ass_color("#FFE84D", 0),
            "outline": _to_ass_color("#111111", 0),
            "outline_size": 4,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 4),
        },
        "neon": {
            "primary": _to_ass_color("#7DF9FF", 0),
            "outline": _to_ass_color("#0057FF", 0),
            "back": _to_ass_color("#050B2E", 12),
            "outline_size": 4,
            "shadow_size": 3,
            "bold": 1,
        },
        "blue_glow": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#1597FF", 0),
            "back": _to_ass_color("#001A3D", 18),
            "outline_size": 5,
            "shadow_size": 3,
            "bold": 1,
        },
        "box": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#111827", 0),
            "back": _to_ass_color("#000000", 82),
            "outline_size": 2,
            "shadow_size": 0,
            "border_style": 3,
            "bold": 1,
        },
        "sticker": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#FF2E8A", 0),
            "back": _to_ass_color("#000000", 0),
            "outline_size": 5,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 3),
        },
        "green_pop": {
            "primary": _to_ass_color("#8CFF4D", 0),
            "outline": _to_ass_color("#053B16", 0),
            "back": _to_ass_color("#001B09", 15),
            "outline_size": 4,
            "shadow_size": 2,
            "bold": 1,
        },
        "karaoke_highlight": {
            "primary": _to_ass_color("#FFE84D", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#111111", 0),
            "back": _to_ass_color("#000000", 12),
            "outline_size": 4,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 3),
        },
        "luxury_gold": {
            "primary": _to_ass_color("#FFD166", 0),
            "secondary": _to_ass_color("#FFF2A6", 0),
            "outline": _to_ass_color("#3A2500", 0),
            "back": _to_ass_color("#120A00", 10),
            "outline_size": 4,
            "shadow_size": 3,
            "bold": 1,
            "font_size": min(160, base_size + 5),
            "spacing": 1,
        },
        "comic_burst": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "secondary": _to_ass_color("#FFE84D", 0),
            "outline": _to_ass_color("#FF3D00", 0),
            "back": _to_ass_color("#000000", 0),
            "outline_size": 6,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 8),
            "scale_x": 104,
        },
        "red_alert": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "secondary": _to_ass_color("#FFD6D6", 0),
            "outline": _to_ass_color("#E11D48", 0),
            "back": _to_ass_color("#2A0008", 14),
            "outline_size": 5,
            "shadow_size": 2,
            "bold": 1,
        },
        "purple_punch": {
            "primary": _to_ass_color("#F5D0FE", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#7E22CE", 0),
            "back": _to_ass_color("#14001F", 18),
            "outline_size": 5,
            "shadow_size": 3,
            "bold": 1,
            "font_size": min(160, base_size + 3),
        },
        "cyan_ice": {
            "primary": _to_ass_color("#E0FBFF", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#0891B2", 0),
            "back": _to_ass_color("#001018", 14),
            "outline_size": 4,
            "shadow_size": 3,
            "bold": 1,
        },
        "orange_sale": {
            "primary": _to_ass_color("#FFB703", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#7C2D12", 0),
            "back": _to_ass_color("#1F0700", 12),
            "outline_size": 5,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 4),
        },
        "white_shadow": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#1F2937", 0),
            "back": _to_ass_color("#000000", 0),
            "outline_size": 2,
            "shadow_size": 4,
            "bold": 1,
        },
        "black_label": {
            "primary": _to_ass_color("#FFFFFF", 0),
            "secondary": _to_ass_color("#FDE68A", 0),
            "outline": _to_ass_color("#111827", 0),
            "back": _to_ass_color("#000000", 78),
            "outline_size": 2,
            "shadow_size": 0,
            "border_style": 3,
            "bold": 1,
            "font_size": min(160, base_size + 2),
        },
        "retro_pixel": {
            "primary": _to_ass_color("#FDE047", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#581C87", 0),
            "back": _to_ass_color("#0F0520", 10),
            "outline_size": 5,
            "shadow_size": 1,
            "bold": 1,
            "spacing": 2,
            "scale_x": 98,
        },
        "soft_pastel": {
            "primary": _to_ass_color("#FCE7F3", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#BE185D", 0),
            "back": _to_ass_color("#2A0517", 12),
            "outline_size": 3,
            "shadow_size": 2,
            "bold": 1,
        },
        "lime_pop": {
            "primary": _to_ass_color("#D9F99D", 0),
            "secondary": _to_ass_color("#FFFFFF", 0),
            "outline": _to_ass_color("#365314", 0),
            "back": _to_ass_color("#071400", 12),
            "outline_size": 5,
            "shadow_size": 2,
            "bold": 1,
            "font_size": min(160, base_size + 3),
        },
    }
    resolved_template_id = requested_template_id
    randomized = requested_template_id == AUTOSU_RANDOM_TEMPLATE_ID
    random_seed = ""
    if randomized:
        seed_int, random_seed = _random_template_seed(input_video, settings)
        rng = random.Random(seed_int)
        pool = sorted(AUTOSU_FIXED_SUBTITLE_TEMPLATE_IDS)
        resolved_template_id = rng.choice(pool) if pool else "default"
    else:
        rng = random.Random(0)

    style = dict(presets.get(resolved_template_id, {}))
    if randomized:
        palettes = [
            ("#FFFFFF", "#000000", "#000000", 8),
            ("#FFE84D", "#111111", "#000000", 10),
            ("#7DF9FF", "#0057FF", "#050B2E", 12),
            ("#FCE7F3", "#BE185D", "#2A0517", 14),
            ("#D9F99D", "#365314", "#071400", 12),
            ("#FFB703", "#7C2D12", "#1F0700", 12),
        ]
        if rng.random() < 0.45:
            primary_hex, outline_hex, back_hex, back_alpha = rng.choice(palettes)
            style["primary"] = _to_ass_color(primary_hex, 0)
            style["secondary"] = _to_ass_color("#FFFFFF", 0)
            style["outline"] = _to_ass_color(outline_hex, 0)
            style["back"] = _to_ass_color(back_hex, back_alpha)
        style["font_size"] = max(18, min(160, int(style.get("font_size", base_size)) + rng.choice([-3, -1, 0, 2, 4])))
        style["outline_size"] = max(1, min(8, int(style.get("outline_size", 3)) + rng.choice([-1, 0, 1])))
        style["shadow_size"] = max(0, min(5, int(style.get("shadow_size", 2)) + rng.choice([-1, 0, 1])))
        style["spacing"] = max(-2, min(5, int(style.get("spacing", 0)) + rng.choice([-1, 0, 0, 1, 2])))
        style["scale_x"] = max(88, min(112, int(style.get("scale_x", 100)) + rng.choice([-4, -2, 0, 2, 4])))
        style["italic"] = 1 if rng.random() < 0.12 else int(style.get("italic", 0) or 0)
        style["bold"] = 1

    style["_requested_template_id"] = requested_template_id
    style["_resolved_template_id"] = resolved_template_id
    style["_randomized"] = bool(randomized)
    style["_random_seed"] = random_seed
    return style


def _wrap_words(words: list[dict[str, Any]], max_words_per_line: int) -> list[tuple[float, float, str]]:
    lines: list[tuple[float, float, str]] = []
    clean_words = [w for w in words if _normalize_text(w.get("word"))]
    if not clean_words:
        return lines
    idx = 0
    block = max(1, int(max_words_per_line or 4))
    while idx < len(clean_words):
        chunk = clean_words[idx : idx + block]
        start = float(chunk[0].get("start") or 0.0)
        end = float(chunk[-1].get("end") or start + 0.4)
        text = " ".join(_normalize_text(item.get("word")) for item in chunk).strip()
        if text:
            lines.append((start, max(end, start + 0.2), text))
        idx += block
    return lines


def _wrap_words_karaoke(words: list[dict[str, Any]], max_words_per_line: int) -> list[tuple[float, float, str]]:
    lines: list[tuple[float, float, str]] = []
    clean_words = [w for w in words if _normalize_text(w.get("word"))]
    if not clean_words:
        return lines
    idx = 0
    block = max(1, min(3, int(max_words_per_line or 3)))
    while idx < len(clean_words):
        chunk = clean_words[idx : idx + block]
        timed_parts: list[tuple[float, float, str]] = []
        for item in chunk:
            start = float(item.get("start") or 0.0)
            end = float(item.get("end") or start + 0.2)
            text = _normalize_text(item.get("word"))
            if text:
                timed_parts.append((start, max(end, start + 0.05), text))
        if timed_parts:
            line_start = timed_parts[0][0]
            line_end = max(timed_parts[-1][1], line_start + 0.2)
            lines.append((line_start, line_end, _ass_raw_text(_karaoke_ass_text(timed_parts, separator=" "))))
        idx += block
    return lines


def _group_tokens(tokens: list[str], group_size: int, joiner: str) -> list[str]:
    clean = [t for t in tokens if _normalize_text(t)]
    if not clean:
        return []
    size = max(1, int(group_size or 1))
    if size <= 1:
        return clean
    grouped: list[str] = []
    for idx in range(0, len(clean), size):
        chunk = joiner.join(clean[idx : idx + size]).strip()
        if chunk:
            grouped.append(chunk)
    return grouped


def _approx_syllable_chunks_from_words(words: list[str], max_syllables: int) -> list[str]:
    # Fallback when true syllable tokenizer is unavailable: split long words
    # into short Thai chunks, then regroup by requested syllable target.
    clean_words = [_normalize_text(w) for w in words if _normalize_text(w)]
    if not clean_words:
        return []
    approx_chars_per_syllable = 3
    chunk_chars = max(2, min(12, int(round(max_syllables * approx_chars_per_syllable))))
    units: list[str] = []
    for word in clean_words:
        if len(word) <= chunk_chars:
            units.append(word)
            continue
        units.extend(_split_thai_segment_text(word, max_chars=chunk_chars))
    return _group_tokens(units, max_syllables, joiner="")


def _thai_segment_chunks(text: str, settings: AutoSuSettings, log: LogCallback) -> list[str]:
    normalized = _normalize_text(text)
    if not normalized:
        return []

    max_syllables = max(1, int(getattr(settings, "max_syllables_per_line", 1) or 1))
    max_words = max(1, int(getattr(settings, "max_words_per_line", 4) or 4))

    try:
        from pythainlp.tokenize import word_tokenize  # type: ignore
        syllable_tokenize = None  # type: ignore[assignment]  # skipped — corpus not bundled, downloads blocked by ProtectHome
    except Exception as exc:
        syllable_tokenize = None  # type: ignore[assignment]
        word_tokenize = None  # type: ignore[assignment]
        log(f"[AutoSu][WARN] pythainlp unavailable ({exc}); fallback tokenization enabled")

    # Primary path: Thai word tokenize (newmm), grouped by max_syllables_per_line.
    # Skip syllable_tokenize("dict") because the syllable_dict_thailand corpus is
    # not bundled with pythainlp and ProtectHome blocks the download path.
    if callable(word_tokenize):
        try:
            try:
                words = word_tokenize(normalized, engine="newmm")
            except TypeError:
                words = word_tokenize(normalized)
            words = [_normalize_text(tok) for tok in words]
            words = [tok for tok in words if tok]
            # Approximate syllable-sized chunks from Thai words so UI line settings
            # still affect output granularity.
            grouped = _approx_syllable_chunks_from_words(words, max_syllables=max_syllables)
            if grouped:
                return grouped
        except Exception as exc:
            log(f"[AutoSu][WARN] word_tokenize(newmm) failed: {exc}")

    # Fallback path with Thai word tokenize.
    if callable(word_tokenize):
        try:
            words = [_normalize_text(tok) for tok in word_tokenize(normalized, engine="newmm")]
            words = [tok for tok in words if tok]
            # If syllable tokenizer is unavailable, approximate syllable-sized chunks
            # from Thai words so UI line settings still affect output granularity.
            grouped = _approx_syllable_chunks_from_words(words, max_syllables=max_syllables)
            if grouped:
                return grouped
        except Exception:
            pass

    # Last fallback: punctuation + fixed char slicing.
    max_chars = max(2, min(24, int(round(max_syllables * 3))))
    log(f"[AutoSu][WARN] using last-resort char fallback max_chars={max_chars}")
    return _split_thai_segment_text(normalized, max_chars=max_chars)


def _split_thai_segment_text(text: str, max_chars: int) -> list[str]:
    normalized = _normalize_text(text)
    if not normalized:
        return []

    # Split by common pause punctuation first to keep readable phrases.
    parts = [p.strip() for p in re.split(r"[,.!?;:|/()\[\]{}]+", normalized) if p.strip()]
    if not parts:
        parts = [normalized]

    chunks: list[str] = []
    limit = max(2, min(48, int(max_chars or 20)))
    for part in parts:
        if len(part) <= limit:
            chunks.append(part)
            continue
        idx = 0
        while idx < len(part):
            segment = part[idx : idx + limit].strip()
            if segment:
                chunks.append(segment)
            idx += limit
    return chunks or [normalized]


def _timed_split_segment(
    start: float,
    end: float,
    chunks: list[str],
    *,
    min_each_sec: float = 0.25,
) -> list[tuple[float, float, str]]:
    if not chunks:
        return []
    duration = max(0.2, float(end) - float(start))
    count = max(1, len(chunks))
    slot = max(min_each_sec, duration / count)

    cues: list[tuple[float, float, str]] = []
    cur = float(start)
    for idx, chunk in enumerate(chunks):
        next_t = cur + slot
        # Force last chunk to end exactly at segment end.
        if idx == count - 1:
            next_t = float(end)
        next_t = max(next_t, cur + 0.2)
        cues.append((cur, next_t, chunk))
        cur = next_t
    return cues


def _timed_split_segment_karaoke(
    start: float,
    end: float,
    chunks: list[str],
    *,
    max_units_per_line: int,
    min_each_sec: float = 0.25,
) -> list[tuple[float, float, str]]:
    timed = _timed_split_segment(start, end, chunks, min_each_sec=min_each_sec)
    if not timed:
        return []
    block = max(1, min(3, int(max_units_per_line or 3)))
    cues: list[tuple[float, float, str]] = []
    for idx in range(0, len(timed), block):
        parts = timed[idx : idx + block]
        line_start = parts[0][0]
        line_end = max(parts[-1][1], line_start + 0.2)
        cues.append((line_start, line_end, _ass_raw_text(_karaoke_ass_text(parts, separator=""))))
    return cues


def _strip_think_and_code_fence(text: str) -> str:
    cleaned = str(text or "")
    # Closed think blocks
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    # Unclosed think block (M3 may run out of tokens mid-think) — drop everything from <think> onward
    cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = cleaned.strip()
    if cleaned.startswith("```"):
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.IGNORECASE | re.DOTALL)
        if match:
            cleaned = match.group(1).strip()
    return cleaned


def _extract_json_object_text(text: str) -> str:
    cleaned = _strip_think_and_code_fence(text)
    if not cleaned:
        return ""
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _parse_minimax_spellfix_content(raw_content: str, expected_count: int) -> list[str] | None:
    json_text = _extract_json_object_text(raw_content)
    if not json_text:
        return None
    try:
        payload = json.loads(json_text)
    except Exception:
        return None
    lines = payload.get("lines") if isinstance(payload, dict) else None
    if not isinstance(lines, list) or len(lines) != expected_count:
        return None
    by_id: dict[int, str] = {}
    for item in lines:
        if not isinstance(item, dict):
            return None
        try:
            idx = int(item.get("id"))
        except Exception:
            return None
        if idx < 1 or idx > expected_count:
            return None
        corrected = _normalize_text(item.get("text"))
        if not corrected:
            return None
        by_id[idx] = corrected
    if len(by_id) != expected_count:
        return None
    return [by_id[i] for i in range(1, expected_count + 1)]


from contextvars import ContextVar

# ContextVar for the per-job AI polish API key. Replaces the previous
# os.environ mutation approach which leaked the key across concurrent
# requests. The worker injects this before running a job and the engine
# reads it via _current_polish_key().
_CURRENT_POLISH_KEY: ContextVar[str] = ContextVar("ai_polish_key", default="")


def _resolve_polish_key() -> str:
    """Resolve the AI polish API key from ContextVar (per-job) or env (default)."""
    ctx_key = _CURRENT_POLISH_KEY.get().strip()
    if ctx_key:
        return ctx_key
    return os.getenv("MINIMAX_API_KEY", "").strip()


def _minimax_spellfix_batch(
    texts: list[str],
    *,
    language_hint: str,
    log: LogCallback,
) -> list[str] | None:
    """Spell-correct a batch of subtitle lines using MiniMax M3.

    M3 is the latest M-series model (1M context, agentic reasoning).
    Supports both OpenAI-compatible and Anthropic-compatible endpoints.
    Uses httpx with connection pooling, retry/backoff, and JSON-only
    structured output.
    """
    if not texts:
        return []

    api_key = _resolve_polish_key()
    if not api_key:
        return None

    # Defaults updated for M3 (was M2.7).
    base_url = os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io").strip().rstrip("/")
    model = os.getenv("MINIMAX_MODEL", "MiniMax-M3").strip() or "MiniMax-M3"
    # API style: openai (default) or anthropic
    api_style = os.getenv("MINIMAX_API_STYLE", "openai").strip().lower()
    if api_style not in ("openai", "anthropic"):
        api_style = "openai"
    # M3 supports up to 1M context but we keep request sizes modest.
    timeout_sec = max(8.0, min(180.0, _env_float("AUTOSU_MINIMAX_TIMEOUT_SEC", 60.0)))
    temperature = max(0.0, min(1.0, _env_float("AUTOSU_MINIMAX_TEMPERATURE", 0.15)))
    top_p = max(0.0, min(1.0, _env_float("AUTOSU_MINIMAX_TOP_P", 0.95)))
    max_tokens = max(64, min(4096, _env_int("AUTOSU_MINIMAX_MAX_COMPLETION_TOKENS", 2048)))
    # M3 supports prompt caching — enable it for repeated system prompts.
    use_cache = _env_flag("AUTOSU_MINIMAX_PROMPT_CACHE", "1")
    # Retry on 429/5xx (M3 has 200 RPM / 10M TPM).
    max_retries = max(0, min(5, _env_int("AUTOSU_MINIMAX_MAX_RETRIES", 3)))
    retry_base_delay = max(0.1, min(5.0, _env_float("AUTOSU_MINIMAX_RETRY_DELAY", 0.8)))

    lines_payload = [{"id": idx + 1, "text": text} for idx, text in enumerate(texts)]
    system_prompt = (
        "You are a subtitle spell-correction engine. "
        "Correct typos and obvious ASR (speech-to-text) errors only. "
        "Do not translate. Do not rewrite style. Do not change meaning. "
        "Do not add or remove lines. "
        "Do NOT think, do NOT reason, do NOT explain. "
        "Return strict JSON only (no markdown, no commentary, no <think> blocks): "
        '{"lines":[{"id":1,"text":"..."}]}. '
        "Preserve the exact id and order of every input line."
    )
    user_prompt = {
        "language_hint": language_hint or "auto",
        "rules": [
            "preserve line count exactly (one line per input id)",
            "preserve semantic meaning and tone",
            "do not include timestamps or speaker tags",
            "fix only obvious misspellings and ASR hallucinations",
            "return JSON object only — no prose, no markdown",
        ],
        "lines": lines_payload,
    }
    user_text = json.dumps(user_prompt, ensure_ascii=False)

    # ---- Build request body per API style ----
    if api_style == "openai":
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "stream": False,
            "temperature": temperature,
            "top_p": top_p,
            "max_completion_tokens": max_tokens,
        }
        if use_cache:
            # OpenAI-style prompt caching hint (M3 supports cache_control blocks)
            body["messages"][0] = {
                "role": "system",
                "content": [
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
            }
        endpoint = f"{base_url}/v1/chat/completions"
    else:
        # Anthropic Messages API style
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "system": system_prompt,
            "messages": [
                {"role": "user", "content": user_text},
            ],
        }
        endpoint = f"{base_url}/anthropic/v1/messages"

    # ---- Send request with httpx (with retry/backoff) ----
    try:
        import httpx  # local import to keep import cost down
    except ImportError:
        log("[AutoSu] minimax spell-fix: httpx not installed, falling back to urllib")
        return _minimax_spellfix_urllib_fallback(
            endpoint=endpoint,
            body=body,
            api_key=api_key,
            timeout_sec=timeout_sec,
            log=log,
            expected_count=len(texts),
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if api_style == "anthropic":
        headers["anthropic-version"] = "2023-06-01"

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.post(endpoint, headers=headers, json=body)
            if resp.status_code == 200:
                payload = resp.json()
                content = _extract_minimax_content(payload, api_style=api_style)
                corrected = _parse_minimax_spellfix_content(content, expected_count=len(texts))
                if corrected is None:
                    log("[AutoSu] minimax spell-fix parse failed, keep original text")
                    return None
                return corrected
            # Retryable status
            if resp.status_code in (429, 500, 502, 503, 504):
                last_exc = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                if attempt < max_retries:
                    delay = retry_base_delay * (2 ** attempt)
                    log(
                        f"[AutoSu] minimax spell-fix retry {attempt + 1}/{max_retries} "
                        f"after {delay:.1f}s (status={resp.status_code})"
                    )
                    time.sleep(delay)
                    continue
            # Non-retryable
            log(
                f"[AutoSu] minimax spell-fix http {resp.status_code}: "
                f"{resp.text[:240]}"
            )
            return None
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = retry_base_delay * (2 ** attempt)
                log(
                    f"[AutoSu] minimax spell-fix network retry "
                    f"{attempt + 1}/{max_retries} after {delay:.1f}s ({exc})"
                )
                time.sleep(delay)
                continue
            log(f"[AutoSu] minimax spell-fix network error: {exc}")
            return None
        except Exception as exc:
            log(f"[AutoSu] minimax spell-fix unexpected error: {exc}")
            return None
    if last_exc:
        log(f"[AutoSu] minimax spell-fix failed after {max_retries} retries: {last_exc}")
    return None


def _extract_minimax_content(payload: dict, *, api_style: str) -> str:
    """Extract text content from either OpenAI or Anthropic response shape."""
    if api_style == "anthropic":
        # Anthropic: {"content": [{"type": "text", "text": "..."}]}
        content = payload.get("content") if isinstance(payload, dict) else None
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text") or ""))
            return "".join(parts)
        if isinstance(content, str):
            return content
        return ""
    # OpenAI: {"choices": [{"message": {"content": "..."}}]}
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices:
        return ""
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return ""


def _minimax_spellfix_urllib_fallback(
    *,
    endpoint: str,
    body: dict,
    api_key: str,
    timeout_sec: float,
    log: LogCallback,
    expected_count: int,
) -> list[str] | None:
    """Last-resort urllib fallback when httpx is unavailable."""
    request_data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urlrequest.Request(
        endpoint,
        data=request_data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlrequest.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            if int(getattr(resp, "status", 200)) != 200:
                log(f"[AutoSu] minimax spell-fix http status={getattr(resp, 'status', 'n/a')}")
                return None
    except urlerror.HTTPError as exc:
        log(f"[AutoSu] minimax spell-fix HTTPError: {exc}")
        return None
    except Exception as exc:
        log(f"[AutoSu] minimax spell-fix request failed: {exc}")
        return None
    try:
        payload = json.loads(raw)
    except Exception:
        return None
    content = _extract_minimax_content(payload, api_style="openai")
    return _parse_minimax_spellfix_content(content, expected_count=expected_count)


def _apply_minimax_spellfix(cues: list[tuple[float, float, str]], settings: AutoSuSettings, log: LogCallback) -> list[tuple[float, float, str]]:
    if not cues:
        return cues
    if not bool(getattr(settings, "audio_polish", True)):
        return cues
    if not _env_flag("AUTOSU_MINIMAX_SPELLFIX_ENABLED", "1"):
        return cues
    if not _resolve_polish_key():
        log("[AutoSu] AI polish skipped: no key set")
        return cues

    # Surface the chosen model + API style at start so the user can see it in logs.
    model = os.getenv("MINIMAX_MODEL", "MiniMax-M3").strip() or "MiniMax-M3"
    api_style = os.getenv("MINIMAX_API_STYLE", "openai").strip().lower() or "openai"
    log(f"[AutoSu] minimax spell-fix: model={model} style={api_style} cues={len(cues)}")

    batch_size = max(8, min(80, _env_int("AUTOSU_MINIMAX_SPELLFIX_BATCH_SIZE", 40)))
    fixed: list[tuple[float, float, str]] = []
    changed = 0
    attempted_lines = 0

    for start_idx in range(0, len(cues), batch_size):
        batch = cues[start_idx : start_idx + batch_size]
        texts = [str(item[2]) for item in batch]
        attempted_lines += len(texts)
        corrected = _minimax_spellfix_batch(texts, language_hint=settings.language, log=log)
        if not corrected or len(corrected) != len(texts):
            fixed.extend(batch)
            continue
        for (start, end, original), new_text in zip(batch, corrected):
            new_text_norm = _normalize_text(new_text)
            original_norm = _normalize_text(original)
            if new_text_norm and new_text_norm != original_norm:
                changed += 1
            fixed.append((start, end, new_text_norm or original_norm))

    log(f"[AutoSu] minimax spell-fix done: changed={changed}/{attempted_lines}")
    return fixed


def _extract_cues_pathumma(
    input_video: Path,
    settings: AutoSuSettings,
    device: str,
    log: LogCallback,
) -> tuple[list[tuple[float, float, str]], str]:
    """Transcribe using the accuracy-mode engine (Thai-specialized).

    Returns (cues, detected_language) in the same format as _extract_cues.
    Engine returns segment-level only (no word timestamps via this code path),
    so we always use segment-level cue mode.
    """
    log = make_redacting_log(log)
    try:
        import torch
    except Exception as exc:
        return [], f"python-torch not available: {exc}"

    # Use global app settings (per-job AutoSuSettings dataclass lacks pathumma_models_dir).
    from ..config import settings as _app_settings
    pathumma_dir = getattr(settings, "pathumma_models_dir", None) or _app_settings.pathumma_models_dir
    if not pathumma_dir.exists():
        return [], (
            f"accuracy-mode engine weights not found at: {pathumma_dir}. "
            "Download with the project setup script (scripts/install.sh) "
            "or set engine.mode='speed' to use the fast-mode engine instead."
        )

    lang = "th" if settings.language in ("th", "auto", "") else settings.language

    (model, processor), was_cached = _get_pathumma_model_cached(
        str(pathumma_dir), device, log
    )
    try:
        result = _pathumma_transcribe(model, processor, input_video, lang, log)
        log(f"[AutoSu] pathumma result keys={list(result.keys())} text_len={len(result.get('text',''))} segs={len(result.get('segments',[]))} err={str(result.get('error',''))[:200]}")
        segments = list(result.get("segments") or [])
        if not segments:
            return [], f"pathumma produced no segments text={result.get('text','')[:100]!r} err={str(result.get('error',''))[:200]}"

        # Pathumma is Thai-tuned -- always use segment-level cues (no word_timestamps).
        log("[AutoSu] subtitle timing mode=segment (pathumma segment-level only)")

        cues: list[tuple[float, float, str]] = []
        max_words = max(1, int(settings.max_words_per_line or 4))
        karaoke_enabled = _is_karaoke_template(settings)
        if karaoke_enabled:
            max_words = min(3, max_words)
            log(f"[AutoSu] karaoke_highlight enabled: ASS kf, max_units_per_line={max_words}")
        max_syllables = max(1, int(getattr(settings, "max_syllables_per_line", 1) or 1))

        detected_language = lang
        for seg in segments:
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            start = float(seg.get("start") or 0.0)
            end = float(seg.get("end") or start + 0.1)
            chunks = _thai_segment_chunks(text, settings, log)
            if not chunks:
                chunks = [text]
            seg_dur = max(0.1, end - start)
            chunk_dur = seg_dur / max(1, len(chunks))
            for i, chunk in enumerate(chunks):
                chunk_start = start + i * chunk_dur
                chunk_end = start + (i + 1) * chunk_dur
                cues.append((chunk_start, chunk_end, chunk))
        if not cues:
            log("[AutoSu] pathumma: no cues produced")
            return [], "pathumma segments had no usable text"
        log(f"[AutoSu] pathumma: {len(cues)} cues produced")
        return cues, ""
    except Exception as chunk_exc:
        import traceback as _tb
        log(f"[AutoSu] pathumma cue chunking failed: {chunk_exc}\n{_tb.format_exc()[:2000]}")
        return [], f"pathumma cue chunking failed: {chunk_exc}"


def _check_vram_available() -> tuple[float, float]:
    """Return (free_mb, total_mb) for the current CUDA device, or (0, 0) if none."""
    try:
        import torch as _t
        if not _t.cuda.is_available():
            return 0.0, 0.0
        free_b, total_b = _t.cuda.mem_get_info()
        return free_b / (1024 * 1024), total_b / (1024 * 1024)
    except Exception:
        return 0.0, 0.0


# Approximate VRAM cost for each model in fp16 (HF transformers). Measured on
# GTX 1060 3GB with the actual models — see benchmark_whisper_all.json.
# Includes CUDA context + cache overhead (~700 MB baseline).
_MODEL_VRAM_MB = {
    "pathumma": 2929,   # Whisper large-v3 fine-tune (fp16)
    "large":    3100,   # OpenAI large-v3 (fp16) — barely fits 3 GB
    "medium":   2089,   # 769 M params — best speed/quality on 3 GB cards
    "small":    2258,   # 244 M params
    "base":     2258,   # 74 M params (still ~700 MB CUDA overhead)
    "tiny":     2259,   # 39 M params
}
# Minimum buffer kept free for activations + KV cache during inference.
_VRAM_HEADROOM_MB = 350


def _pick_model_for_vram(requested: str, free_mb: float) -> tuple[str, str]:
    """Return (model_to_use, note) — fall back to a smaller model if the
    requested one won't fit in current free VRAM.

    Decision order: if requested fits → keep it. Otherwise try smaller models
    in this order: large → pathumma → medium → small → base → tiny.
    The note uses generic "quality"/"fast"/"lightweight" labels so internal
    model names never appear in user-facing logs.
    """
    requested = requested or "pathumma"
    order = ["large", "pathumma", "medium", "small", "base", "tiny"]
    needed = _MODEL_VRAM_MB.get(requested, 3000)
    if free_mb >= needed + _VRAM_HEADROOM_MB:
        return requested, ""
    fallback = None
    for cand in order:
        if _MODEL_VRAM_MB.get(cand, 99999) + _VRAM_HEADROOM_MB <= free_mb:
            fallback = cand
            break
    if fallback is None:
        return "tiny", f"warn: only {free_mb:.0f} MB VRAM free, no safe model"
    if fallback == requested:
        return requested, ""
    # Redact model names → generic labels for the user-facing log
    qual = "high-quality" if fallback in ("large", "pathumma") else (
        "balanced" if fallback == "medium" else "lightweight"
    )
    return fallback, (
        f"requested engine needs ~{needed} MB but only {free_mb:.0f} MB free; "
        f"auto-fallback to '{qual}' engine (~{_MODEL_VRAM_MB[fallback]} MB)"
    )


def _extract_cues(input_video: Path, settings: AutoSuSettings, log: LogCallback) -> tuple[list[tuple[float, float, str]], str]:
    # Wrap the log callback so engine-internal AI names never leak.
    log = make_redacting_log(log)
    # whisper is imported lazily inside _get_whisper_model_cached.
    try:
        import torch
    except Exception as exc:
        return [], f"python-torch not available: {exc}"

    model_dir = APP_DIR / "models" / "whisper"
    model_dir.mkdir(parents=True, exist_ok=True)
    # `mode` is the user-facing knob; map to the right engine backend here.
    # Internal model names stay out of user-facing logs.
    requested_model = str(settings.model_name or "pathumma").strip().lower() or "pathumma"
    if requested_model not in {"tiny", "base", "small", "medium", "large", "pathumma"}:
        requested_model = "pathumma"
    mode = str(getattr(settings, "mode", "accuracy") or "accuracy").strip().lower() or "accuracy"
    if mode not in {"accuracy", "speed", "auto"}:
        mode = "accuracy"
    # GPU required: no CPU fallback (prevents OOM from slow CPU + memory leak)
    device = "cuda" if torch.cuda.is_available() else None
    if device is None:
        raise RuntimeError(
            "❌ Subtitle feature requires GPU. No CUDA detected. "
            "Set APP_SUBTITLE_PIPELINE_ENABLED=false to disable subtitle jobs, "
            "or run on a GPU-enabled server."
        )
    # VRAM-aware model selection: if requested model won't fit, fall back
    # to the largest model that does. Logged so users can see the swap.
    free_mb, total_mb = _check_vram_available()
    if total_mb > 0:
        model_name, note = _pick_model_for_vram(requested_model, free_mb)
        if note:
            log(f"[AutoSu] {note}")
        # Translate internal model_name to user-facing mode label
        mode_label = {"large": "high-quality", "pathumma": "high-quality",
                      "medium": "balanced", "small": "lightweight",
                      "base": "lightweight", "tiny": "minimal"}.get(model_name, model_name)
        log(f"[AutoSu] VRAM free={free_mb:.0f} MB / total={total_mb:.0f} MB → user-mode={mode}, engine={mode_label}")
    else:
        model_name = requested_model

    # Pathumma branch (Sprint 4): Thai-specialized Whisper large-v3 via HF transformers.
    if model_name == "pathumma":
        from ..config import settings as _app_settings
        _pd = _app_settings.pathumma_models_dir
        if not _pd.exists():
            # Auto-fallback: Pathumma weights missing → use whisper-medium
            log(
                f"[AutoSu] accuracy-mode weights not found at {_pd}. "
                "Auto-falling back to fast-mode engine (best accuracy on 3 GB cards)."
            )
            model_name = "medium"
            # fall through to medium branch below
        else:
            return _extract_cues_pathumma(input_video, settings, device, log)

    # Cached openai-whisper model: load once, reuse across requests.
    # torch is imported lazily inside _get_whisper_model_cached.
    model, was_cached = _get_whisper_model_cached(model_name, device, log)
    try:
        transcribe_kwargs: dict[str, Any] = {
            "word_timestamps": True,
            "verbose": False,
            "fp16": True,  # device=cuda always (forced GPU)
        }
        if settings.language != "auto":
            transcribe_kwargs["language"] = settings.language
        # Wrap transcribe in autocast so the fp32 mel features are downcast on
        # the fly to match our pre-cast fp16 model weights. Without this we get
        # "expected scalar type Float but found Half" because openai-whisper's
        # internal dtype detection assumes fp32 weights + autocast, not fp16
        # weights from .half().
        import torch as _torch
        if device == "cuda":
            with _torch.cuda.amp.autocast(dtype=_torch.float16):
                result = model.transcribe(str(input_video), **transcribe_kwargs)
        else:
            result = model.transcribe(str(input_video), **transcribe_kwargs)
        segments = list(result.get("segments") or [])
        if not segments:
            return [], "whisper produced no segments"

        detected_language = str(result.get("language") or settings.language or "").strip().lower()
        # Thai word timestamps are often split into very short token cues that flicker too fast.
        # Prefer segment-level cues for Thai to keep subtitle timing readable and stable.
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
        max_syllables = max(1, int(getattr(settings, "max_syllables_per_line", 1) or 1))
        if prefer_segment_cues:
            log(
                "[AutoSu] thai grouping config: "
                f"max_syllables_per_line={max_syllables} max_words_per_line={max_words}"
            )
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
                                start,
                                max(end, start + 0.2),
                                chunks,
                                max_units_per_line=max_words,
                            )
                        )
                    else:
                        cues.extend(_timed_split_segment(start, max(end, start + 0.2), chunks))
                else:
                    if karaoke_enabled:
                        tokens = [_normalize_text(token) for token in text.split() if _normalize_text(token)]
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
        # Singleton: do NOT del model here. The model is kept in _WHISPER_MODEL_CACHE
        # for reuse on the next request. Idle-unload is handled by
        # _whisper_sweep_idle_models() (called lazily on next request).
        # We still gc.collect() + empty_cache() so per-request intermediates are freed.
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


def _write_srt(cues: list[tuple[float, float, str]], srt_path: Path) -> None:
    rows: list[str] = []
    for idx, (start, end, text) in enumerate(cues, start=1):
        rows.append(str(idx))
        rows.append(f"{_sec_to_srt(start)} --> {_sec_to_srt(end)}")
        rows.append(text)
        rows.append("")
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text("\n".join(rows), encoding="utf-8")


# ---------------------------------------------------------------------------
# Subtitle Trim Silence — integrated before burn-in (M13, 2026-08-30)
# ---------------------------------------------------------------------------
def _maybe_trim_silence(
    src: Path,
    cues: list[tuple[float, float, str]],
    settings: Any,
    log: LogCallback,
) -> tuple[list[tuple[float, float, str]], Path, dict[str, Any]]:
    """Apply subtitle trim if enabled. Returns (realigned_cues, source_path, manifest).

    When trim_silence is enabled the engine:
      1. Calls subtitle_trim_engine.trim_silence_proxy() to remove silence
         intervals and produce a trimmed source video.
      2. Re-aligns cue times by subtracting cumulative cut intervals
         so they stay in sync with the trimmed audio.
      3. Falls back to the original video + cues if anything goes wrong.
    """
    manifest: dict[str, Any] = {
        "applied": False,
        "skipped_reason": "trim_disabled",
        "before_duration": 0.0,
        "after_duration": 0.0,
        "removed_duration": 0.0,
        "silence_intervals": [],
    }
    try:
        trim_enabled = bool(getattr(settings, "trim_silence", False))
    except Exception:
        trim_enabled = False
    if not trim_enabled:
        return cues, src, manifest

    try:
        from ..services.subtitle_trim_engine import (
            trim_silence_proxy as _trim_fn,
            re_align_cues as _realign_fn,
        )
    except Exception as exc:
        log(f"[AutoSu] subtitle trim import failed: {exc}")
        manifest["skipped_reason"] = "engine_unavailable"
        return cues, src, manifest

    trim_runtime_obj = type("R", (), {
        "trim_silence": getattr(settings, "trim_silence", False),
        "trim_silence_threshold_db": getattr(settings, "trim_silence_threshold_db", -40.0),
        "trim_silence_min_silence_sec": getattr(settings, "trim_silence_min_silence_sec", 0.5),
        "trim_silence_margin_sec": getattr(settings, "trim_silence_margin_sec", 0.0),
        "trim_silence_min_keep_sec": getattr(settings, "trim_silence_min_keep_sec", 0.08),
        "trim_silence_min_output_sec": getattr(settings, "trim_silence_min_output_sec", 1.0),
    })()

    work_dir = src.parent / "_trim_work"
    try:
        trimmed_path, trim_result = _trim_fn(
            src, work_dir, trim_runtime_obj, log, ffmpeg_exe=get_ffmpeg_path(),
        )
    except Exception as exc:
        log(f"[AutoSu] subtitle trim exception: {exc}")
        manifest["skipped_reason"] = "trim_exception"
        return cues, src, manifest

    manifest = trim_result.to_dict()
    manifest["applied"] = not trim_result.skipped

    if trim_result.skipped:
        return cues, src, manifest

    # Re-align cues by the same silence intervals so subtitle timing matches.
    realigned = _realign_fn(
        cues,
        trim_result.silence_intervals or [],
        margin_sec=trim_runtime_obj.trim_silence_margin_sec,
    )
    return realigned, trimmed_path, manifest


def _ffprobe_video_size(path: Path) -> tuple[int, int]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "json",
        str(path),
    ]
    ok, out = _run_ffmpeg_cmd(cmd, log_func=None)
    if not ok:
        return 1080, 1920
    try:
        text = str(out or "{}")
        json_start = text.find("{")
        if json_start > 0:
            text = text[json_start:]
        data = json.loads(text or "{}")
        stream = (data.get("streams") or [{}])[0]
        width = int(stream.get("width") or 0)
        height = int(stream.get("height") or 0)
        if width > 0 and height > 0:
            return width, height
    except Exception:
        pass
    return 1080, 1920


def _write_ass(
    cues: list[tuple[float, float, str]],
    ass_path: Path,
    input_video: Path,
    settings: AutoSuSettings,
) -> tuple[Path, int, int, dict[str, Any]]:
    width, height = _ffprobe_video_size(input_video)
    width = max(64, int(width))
    height = max(64, int(height))
    font_name = "Arial"
    if settings.font_path:
        font_name = Path(settings.font_path).stem or "Arial"

    box_opacity = max(0, min(100, int(settings.background_opacity or 25)))
    use_box_style = box_opacity >= 70
    outline_size = 2 if use_box_style else max(1, min(3, int(round(1 + (box_opacity / 60.0)))))
    shadow_size = 0 if use_box_style else 1

    position_percent = max(0, min(100, int(settings.position_percent or 100)))
    # Match UI preview semantics: percent represents the visual center point from top.
    y = int(round((position_percent / 100.0) * height))
    min_y = max(26, int(round(height * 0.05)))
    max_y = min(height - 26, int(round(height * 0.95)))
    y = max(min_y, min(max_y, y))
    x = int(round(width / 2))

    primary = _to_ass_color(settings.font_color, 0)
    secondary = primary
    outline = _to_ass_color(settings.border_color, 0)
    back = _to_ass_color(settings.background_color, box_opacity)
    font_size = max(18, min(160, int(settings.font_size or 44)))
    bold = 0
    italic = 0
    spacing = 0
    scale_x = 100
    border_style = 3 if use_box_style else 1
    template_style = _subtitle_template_style(settings, input_video=input_video)
    primary = template_style.get("primary", primary)
    secondary = template_style.get("secondary", secondary)
    outline = template_style.get("outline", outline)
    back = template_style.get("back", back)
    font_size = max(18, min(160, int(template_style.get("font_size", font_size))))
    outline_size = max(0, min(8, int(template_style.get("outline_size", outline_size))))
    shadow_size = max(0, min(5, int(template_style.get("shadow_size", shadow_size))))
    border_style = 3 if int(template_style.get("border_style", border_style)) == 3 else 1
    bold = 1 if int(template_style.get("bold", bold)) else 0
    italic = 1 if int(template_style.get("italic", italic)) else 0
    spacing = max(-5, min(8, int(template_style.get("spacing", spacing))))
    scale_x = max(80, min(125, int(template_style.get("scale_x", scale_x))))
    template_info = {
        "requested_template_id": str(template_style.get("_requested_template_id", "default") or "default"),
        "resolved_template_id": str(template_style.get("_resolved_template_id", "default") or "default"),
        "randomized": bool(template_style.get("_randomized", False)),
        "random_seed": str(template_style.get("_random_seed", "") or ""),
    }

    rows: list[str] = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"; AutoSuTemplateRequested: {template_info['requested_template_id']}",
        f"; AutoSuTemplateResolved: {template_info['resolved_template_id']}",
        f"; AutoSuTemplateRandomized: {str(template_info['randomized']).lower()}",
        f"; AutoSuTemplateRandomSeed: {template_info['random_seed']}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Default,"
        f"{font_name},{font_size},{primary},{secondary},{outline},{back},"
        f"{bold},{italic},0,0,{scale_x},100,{spacing},0,{border_style},{outline_size},{shadow_size},5,20,20,0,1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for start, end, text in cues:
        safe_text = _strip_ass_raw_prefix(text) if _is_ass_raw_text(text) else _ass_escape_text(text)
        if not safe_text:
            continue
        s = _sec_to_ass(start)
        e = _sec_to_ass(max(end, start + 0.2))
        rows.append(f"Dialogue: 0,{s},{e},Default,,0,0,0,,{{\\an5\\pos({x},{y})}}{safe_text}")

    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text("\n".join(rows), encoding="utf-8")
    return ass_path, width, height, template_info


def _subtitle_alignment(settings: AutoSuSettings) -> tuple[int, int]:
    position_percent = max(0, min(100, int(settings.position_percent or 100)))
    # Use finer vertical placement from position_percent.
    # top    (0..45): Alignment=8 with increasing top margin
    # center (46..54): Alignment=5
    # bottom (55..100): Alignment=2 with increasing bottom margin
    if position_percent <= 45:
        margin_v = int(round(18 + (position_percent / 45.0) * 240))
        return 8, margin_v
    if position_percent >= 55:
        margin_v = int(round(18 + ((100 - position_percent) / 45.0) * 240))
        return 2, margin_v
    return 5, 20


def _build_subtitles_filter(srt_path: Path, settings: AutoSuSettings) -> str:
    align, margin_v = _subtitle_alignment(settings)
    font_name = "Arial"
    if settings.font_path:
        font_name = Path(settings.font_path).stem or "Arial"
    box_opacity = max(0, min(100, int(settings.background_opacity or 45)))
    # BorderStyle=3 draws an opaque full-line box and can look like giant black blocks.
    # Keep readability by default with outline text, and only enable boxed style on very high opacity.
    use_box_style = box_opacity >= 70
    outline_size = 2 if use_box_style else max(1, min(4, int(round(1 + (box_opacity / 45.0)))))
    shadow_size = 0 if use_box_style else max(0, min(2, int(round(box_opacity / 50.0))))
    style = ",".join(
        [
            f"FontName={_ffmpeg_escape_filter_value(font_name)}",
            f"FontSize={max(18, min(160, int(settings.font_size or 56)))}",
            f"PrimaryColour={_to_ass_color(settings.font_color, 0)}",
            f"OutlineColour={_to_ass_color(settings.border_color, 0)}",
            f"BackColour={_to_ass_color(settings.background_color, box_opacity)}",
            f"BorderStyle={3 if use_box_style else 1}",
            f"Outline={outline_size}",
            f"Shadow={shadow_size}",
            f"Alignment={align}",
            f"MarginV={margin_v}",
        ]
    )
    filter_value = f"subtitles='{_ffmpeg_filter_path(srt_path)}':force_style='{style}'"
    font_dir = str(Path(settings.font_path).expanduser().resolve().parent) if settings.font_path else ""
    if font_dir:
        escaped_dir = _ffmpeg_filter_path(Path(font_dir))
        filter_value = f"{filter_value}:fontsdir='{escaped_dir}'"
    return filter_value


def _run_ffmpeg_burn(
    input_video: Path,
    srt_path: Path,
    cues: list[tuple[float, float, str]],
    output_video: Path,
    settings: AutoSuSettings,
    *,
    initial_encoder: str,
    encoder_chain: list[str],
    log: LogCallback,
    cancel_check=None,
) -> tuple[bool, str, str, bool, dict[str, Any]]:
    ffmpeg_exe = get_ffmpeg_path()
    ass_path: Path | None = None
    template_info: dict[str, Any] = {}
    try:
        ass_path, play_w, play_h, template_info = _write_ass(cues, srt_path.with_suffix(".ass"), input_video, settings)
        filter_expr = f"subtitles='{_ffmpeg_filter_path(ass_path)}'"
        font_dir = str(Path(settings.font_path).expanduser().resolve().parent) if settings.font_path else ""
        if font_dir:
            filter_expr = f"{filter_expr}:fontsdir='{_ffmpeg_filter_path(Path(font_dir))}'"
        log(
            "[AutoSu] burn positioning via ASS "
            f"position_percent={settings.position_percent} play_res={play_w}x{play_h}"
            f" template={template_info.get('requested_template_id', 'default')}"
            f"->{template_info.get('resolved_template_id', 'default')}"
            f" randomized={template_info.get('randomized', False)}"
        )
    except Exception as exc:
        log(f"[AutoSu] ASS prepare failed -> fallback legacy force_style: {exc}")
        filter_expr = _build_subtitles_filter(srt_path, settings)
    attempted: list[str] = []
    chain = [enc for enc in encoder_chain if _normalize_encoder_name(enc)]
    if not chain:
        chain = ["libx264"]
    for idx, candidate in enumerate(chain):
        enc = _normalize_encoder_name(candidate) or "libx264"
        attempted.append(enc)
        cmd = [
            str(ffmpeg_exe),
            "-y",
            "-i",
            str(input_video),
            "-vf",
            filter_expr,
            *_build_video_encode_args(enc),
            "-c:a",
            "copy",
            str(output_video),
        ]
        log(f"[AutoSu] ffmpeg burn attempt encoder={enc}")
        try:
            ok, output = _run_ffmpeg_cmd(cmd, log_func=log, cancel_check=cancel_check)
        except Exception as exc:
            if idx >= len(chain) - 1:
                return False, str(exc), enc, (enc != _normalize_encoder_name(initial_encoder)), template_info
            continue
        output = str(output or "").strip()
        if ok:
            if output:
                log("[AutoSu] ffmpeg burn finished")
            return True, "", enc, (enc != _normalize_encoder_name(initial_encoder)), template_info
        if cancel_check and cancel_check():
            return False, "cancelled during ffmpeg burn", enc, (enc != _normalize_encoder_name(initial_encoder)), template_info
        if idx < len(chain) - 1:
            log(f"[AutoSu][WARN] encoder failed={enc}, fallback next")
            continue
        return False, output[-1200:] if output else "ffmpeg failed", enc, (enc != _normalize_encoder_name(initial_encoder)), template_info
    return False, "ffmpeg failed", chain[-1], (chain[-1] != _normalize_encoder_name(initial_encoder)), template_info


def run_autosu_on_outputs(
    output_paths: list[str],
    settings: AutoSuSettings,
    *,
    output_root: str | Path | None = None,
    log_cb: LogCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> dict[str, Any]:
    log = log_cb or _noop
    cancelled = cancel_check or _cancel_false
    ffmpeg_exe = get_ffmpeg_path()
    initial_encoder, encoder_chain = _resolve_autosu_encoder_chain(ffmpeg_exe)
    log(
        "[AutoSu] encoder chain resolved "
        f"initial={initial_encoder} chain={encoder_chain}"
    )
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
        item = {
            "input": str(src),
            "srt_path": str(srt_path),
            "output": str(out_path),
            "ok": False,
            "error": "",
            "initial_encoder": initial_encoder,
            "used_encoder": "",
            "encoder_fallback_used": False,
            "template_requested": _normalize_runner_template_id(getattr(settings, "subtitle_template_id", "default")),
            "template_resolved": "",
            "template_randomized": False,
            "template_random_seed": "",
            "subtitle_trim": {"applied": False},
        }
        try:
            withsub_dir.mkdir(parents=True, exist_ok=True)
            log(f"[AutoSu] transcribing: {src.name}")
            cues, err = _extract_cues(src, settings, log)
            if err:
                item["error"] = err
                errors.append(f"{src.name}: {err}")
                items.append(item)
                continue
            cues = _apply_minimax_spellfix(cues, settings, log)
            # M13 (2026-08-30): subtitle trim silence — applied AFTER polish
            # (so polish sees the original timing) and BEFORE SRT/burn
            # (so cues are re-aligned to the trimmed timeline).
            cues, src, trim_manifest = _maybe_trim_silence(src, cues, settings, log)
            item["subtitle_trim"] = trim_manifest
            _write_srt(cues, srt_path)
            log(f"[AutoSu] burning subtitle: {src.name}")
            ok, burn_err, used_encoder, encoder_fallback, template_info = _run_ffmpeg_burn(
                src,
                srt_path,
                cues,
                out_path,
                settings,
                initial_encoder=initial_encoder,
                encoder_chain=encoder_chain,
                log=log,
                cancel_check=cancelled,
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
            # Include ALL artifacts (mp4, ass, srt) in output_paths so users can
            # download them via /api/jobs/{id}/download and re-burn / export SRT
            generated_outputs.append(str(out_path))
            for ext in (".ass", ".srt"):
                sidecar = Path(str(out_path).replace(".mp4", ext))
                # Normalize: out_path is ".../name.autosu.mp4" → srt is ".../name.autosu.srt"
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

