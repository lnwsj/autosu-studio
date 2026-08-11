"""L1 Unit: template ID + font + encoder normalization helpers."""
from __future__ import annotations

import pytest

from app.core.autosu_settings import (
    _normalize_subtitle_template_id,
    _normalize_font_path,
    default_font_path_for_host,
)
from app.core.engine.encoder import _normalize_encoder_name
from app.core.engine.templates import _normalize_runner_template_id


@pytest.mark.unit
class TestNormalizeSubtitleTemplateId:
    """Validate + normalize subtitle template IDs (default if unknown)."""

    def test_valid_template_unchanged(self):
        # Should pass through if in AUTOSU_SUBTITLE_TEMPLATE_IDS
        for tid in ["yellow_pop", "box", "outline", "karaoke_highlight"]:
            result = _normalize_subtitle_template_id(tid)
            assert result == tid

    def test_unknown_returns_default(self):
        assert _normalize_subtitle_template_id("nonexistent_template") == "default"

    def test_empty_returns_default(self):
        assert _normalize_subtitle_template_id("") == "default"

    def test_none_returns_default(self):
        assert _normalize_subtitle_template_id(None) == "default"

    def test_uppercase_normalized_to_lowercase(self):
        # "YELLOW_POP" → "yellow_pop"
        result = _normalize_subtitle_template_id("YELLOW_POP")
        assert result == "yellow_pop"

    def test_hyphen_replaced_with_underscore(self):
        # "yellow-pop" → "yellow_pop"
        result = _normalize_subtitle_template_id("yellow-pop")
        assert result == "yellow_pop"

    def test_whitespace_stripped(self):
        # "  yellow_pop  " → "yellow_pop"
        result = _normalize_subtitle_template_id("  yellow_pop  ")
        assert result == "yellow_pop"

    def test_combined_normalization(self):
        # "  Yellow-Pop  " → "yellow_pop"
        result = _normalize_subtitle_template_id("  Yellow-Pop  ")
        assert result == "yellow_pop"


@pytest.mark.unit
class TestNormalizeRunnerTemplateId:
    """Same behavior as subtitle template ID."""

    def test_valid_runner_template(self):
        result = _normalize_runner_template_id("default")
        assert result == "default"

    def test_unknown_returns_default(self):
        assert _normalize_runner_template_id("xyz") == "default"

    def test_none_returns_default(self):
        assert _normalize_runner_template_id(None) == "default"


@pytest.mark.unit
class TestNormalizeFontPath:
    """Normalize font path (reject Windows paths on Linux, handle backslashes)."""

    def test_empty_returns_default(self):
        result = _normalize_font_path("")
        # Returns default font for host (Linux path)
        assert result == default_font_path_for_host()

    def test_none_returns_default(self):
        result = _normalize_font_path(None)
        assert result == default_font_path_for_host()

    def test_linux_path_unchanged(self):
        linux_path = "/usr/share/fonts/truetype/noto/NotoSansThai.ttf"
        result = _normalize_font_path(linux_path)
        assert result == linux_path

    def test_windows_drive_letter_rejected_on_linux(self):
        # On Linux, "C:\\Fonts\\..." should be rejected → returns default
        result = _normalize_font_path("C:\\Windows\\Fonts\\arial.ttf")
        assert result == default_font_path_for_host()

    def test_backslashes_converted_to_forward(self):
        # Backslashes without drive letter → converted to forward slashes
        # (only if no forward slash present)
        result = _normalize_font_path("fonts\\noto\\thai.ttf")
        # Source: `if "\\" in raw and "/" not in raw: raw = raw.replace(...)`
        # Since no "/" present, backslashes become forward slashes
        assert "/" in result
        assert "\\" not in result

    def test_mixed_slashes_unchanged(self):
        # If both / and \ present, kept as-is
        result = _normalize_font_path("fonts\\noto/thai.ttf")
        assert result == "fonts\\noto/thai.ttf"

    def test_whitespace_stripped(self):
        result = _normalize_font_path("  /usr/share/fonts/  ")
        assert result == "/usr/share/fonts/"


@pytest.mark.unit
class TestNormalizeEncoderName:
    """Lowercase + strip encoder names (libx264, h264_nvenc, etc.)."""

    def test_empty_returns_empty(self):
        assert _normalize_encoder_name("") == ""

    def test_none_returns_empty(self):
        assert _normalize_encoder_name(None) == ""

    def test_already_normalized(self):
        assert _normalize_encoder_name("libx264") == "libx264"
        assert _normalize_encoder_name("h264_nvenc") == "h264_nvenc"

    def test_uppercase_normalized(self):
        assert _normalize_encoder_name("LIBX264") == "libx264"
        assert _normalize_encoder_name("H264_NVENC") == "h264_nvenc"

    def test_whitespace_stripped(self):
        assert _normalize_encoder_name("  libx264  ") == "libx264"

    def test_mixed_case(self):
        assert _normalize_encoder_name("LibX264") == "libx264"
