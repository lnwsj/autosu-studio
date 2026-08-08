"""AutoSu engine package — AI subtitle engine (refactored from autosu_engine.py).

Modules:
- ``_common``        — types, scrubber, env helpers, memory stats
- ``head_detector``  — karaoke head-anchored positioning (BlazeFace)
- ``whisper``        — Whisper model caching (singleton + idle unload)
- ``pathumma``       — Pathumma (NECTEC Thai Whisper) caching + transcribe
- ``encoder``        — ffmpeg encoder selection chain
- ``srt_ass``        — SRT/ASS format helpers (time, color, escape)
- ``karaoke``        — karaoke highlight text rendering
- ``templates``      — subtitle template style + random picker
- ``thai``           — Thai-aware text chunking + word wrapping
- ``spellfix``       — M3 spellfix content parsing + batch API
- ``minimax_api``    — API response extraction + urllib fallback + apply
- ``transcribe``     — main transcription entry (_extract_cues)
- ``burn``           — SRT/ASS writing + ffmpeg burn pipeline
- ``pipeline``       — main run_autosu_on_outputs orchestrator
"""
from .pipeline import autosu_release_all, run_autosu_on_outputs

__all__ = ["run_autosu_on_outputs", "autosu_release_all"]
