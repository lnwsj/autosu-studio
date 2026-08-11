"""L1 Unit tests: pure functions, no I/O, < 0.1s each.

These test the helpers in app/core/ that have no side effects:
- scrub_model_names (brand name leak prevention)
- _normalize_hex_color, _to_ass_color (color format)
- _sec_to_srt, _sec_to_ass (time format)
- _normalize_subtitle_template_id, _normalize_font_path, _normalize_encoder_name
- _env_flag, _env_int, _env_float (env var parsing)
- _ass_escape_text, _strip_ass_raw_prefix, _is_ass_raw_text, _normalize_text
- _strip_think_and_code_fence, _extract_json_object_text (LLM cleanup)
- _group_tokens, _split_thai_segment_text, _approx_syllable_chunks_from_words
- _wrap_words, _wrap_words_karaoke
- _format_mem, _ffmpeg_escape_filter_value
- _karaoke_duration_cs

Run: pytest tests/unit/ -v
Time: < 1s total
"""
