"""Backward-compat shim — use ``app.core.engine`` instead.

The 2365 LoC original file was refactored into a 14-module package.
All public API is re-exported here.
"""
from .engine import (
    autosu_release_all,
    run_autosu_on_outputs,
)
from .engine._common import (
    LogCallback,
    CancelCheck,
    _MODEL_SCRUB_MAP,
    _format_mem,
    get_memory_stats,
    scrub_model_names,
)
from .engine.burn import (
    _build_subtitles_filter,
    _ffprobe_video_size,
    _run_ffmpeg_burn,
    _write_ass,
    _write_srt,
)
from .engine.encoder import (
    _build_video_encode_args,
    _ffmpeg_supports_encoder,
    _normalize_encoder_name,
    _resolve_autosu_encoder_chain,
)
from .engine.head_detector import (
    detect_head_positions,
)
from .engine.karaoke import (
    _ass_raw_text,
    _is_ass_raw_text,
    _is_karaoke_template,
    _karaoke_ass_text,
    _karaoke_duration_cs,
    _strip_ass_raw_prefix,
)
from .engine.minimax_api import (
    _apply_minimax_spellfix,
    _extract_minimax_content,
    _minimax_spellfix_urllib_fallback,
)
from .engine.pathumma import (
    _get_pathumma_model_cached,
    _pathumma_release_cached_models,
    _pathumma_transcribe,
)
from .engine.spellfix import (
    _extract_json_object_text,
    _minimax_spellfix_batch,
    _parse_minimax_spellfix_content,
    _strip_think_and_code_fence,
)
from .engine.srt_ass import (
    _ass_escape_text,
    _ffmpeg_escape_filter_value,
    _ffmpeg_filter_path,
    _normalize_text,
    _sec_to_ass,
    _sec_to_srt,
    _to_ass_color,
)
from .engine.templates import (
    _normalize_runner_template_id,
    _random_template_seed,
    _subtitle_template_style,
)
from .engine.thai import (
    _approx_syllable_chunks_from_words,
    _group_tokens,
    _split_thai_segment_text,
    _thai_segment_chunks,
    _timed_split_segment,
    _timed_split_segment_karaoke,
    _wrap_words,
    _wrap_words_karaoke,
)
from .engine.transcribe import (
    _extract_cues,
    _extract_cues_pathumma,
)
from .engine.whisper import (
    _get_whisper_model_cached,
    _whisper_cache_max_models,
    _whisper_cache_snapshot,
    _whisper_enforce_cache_limit,
    _whisper_idle_unload_seconds,
    _whisper_release_cached_models,
    _whisper_sweep_idle_models,
    _whisper_sweep_interval_seconds,
    _whisper_unload_after_run_enabled,
)

__all__ = [
    "run_autosu_on_outputs", "autosu_release_all",
    "LogCallback", "CancelCheck", "_MODEL_SCRUB_MAP",
    "get_memory_stats", "_format_mem", "scrub_model_names",
    "scrub_model_names", "_build_subtitles_filter", "_ffprobe_video_size",
    "_run_ffmpeg_burn", "_write_ass", "_write_srt",
    "_build_video_encode_args", "_ffmpeg_supports_encoder",
    "_normalize_encoder_name", "_resolve_autosu_encoder_chain",
    "detect_head_positions",
    "_ass_raw_text", "_is_ass_raw_text", "_is_karaoke_template",
    "_karaoke_ass_text", "_karaoke_duration_cs", "_strip_ass_raw_prefix",
    "_apply_minimax_spellfix", "_extract_minimax_content",
    "_minimax_spellfix_urllib_fallback",
    "_get_pathumma_model_cached", "_pathumma_release_cached_models", "_pathumma_transcribe",
    "_extract_json_object_text", "_minimax_spellfix_batch",
    "_parse_minimax_spellfix_content", "_strip_think_and_code_fence",
    "_ass_escape_text", "_ffmpeg_escape_filter_value", "_ffmpeg_filter_path",
    "_normalize_text", "_sec_to_ass", "_sec_to_srt", "_to_ass_color",
    "_normalize_runner_template_id", "_random_template_seed", "_subtitle_template_style",
    "_approx_syllable_chunks_from_words", "_group_tokens",
    "_split_thai_segment_text", "_thai_segment_chunks",
    "_timed_split_segment", "_timed_split_segment_karaoke",
    "_wrap_words", "_wrap_words_karaoke",
    "_extract_cues", "_extract_cues_pathumma",
    "_get_whisper_model_cached", "_whisper_cache_max_models",
    "_whisper_cache_snapshot", "_whisper_enforce_cache_limit",
    "_whisper_idle_unload_seconds", "_whisper_release_cached_models",
    "_whisper_sweep_idle_models", "_whisper_sweep_interval_seconds",
    "_whisper_unload_after_run_enabled",
]
