"""L1 Unit: color format helpers (_normalize_hex_color, _to_ass_color)."""
from __future__ import annotations

import pytest

from app.core.autosu_settings import _normalize_hex_color
from app.core.engine.srt_ass import _to_ass_color


@pytest.mark.unit
class TestNormalizeHexColor:
    """Validate #RRGGBB input → return normalized hex (uppercase with #)."""

    def test_valid_6_digit_hex(self):
        assert _normalize_hex_color("#FF00AA", "#000000") == "#FF00AA"

    def test_lowercase_normalized_to_uppercase(self):
        assert _normalize_hex_color("#ff00aa", "#000000") == "#FF00AA"

    def test_mixed_case_normalized(self):
        assert _normalize_hex_color("#fF00Aa", "#000000") == "#FF00AA"

    def test_no_hash_prefix_accepted(self):
        assert _normalize_hex_color("FF00AA", "#000000") == "#FF00AA"

    def test_0x_prefix_accepted(self):
        assert _normalize_hex_color("0xFF00AA", "#000000") == "#FF00AA"

    def test_empty_string_returns_fallback(self):
        assert _normalize_hex_color("", "#FFFFFF") == "#FFFFFF"

    def test_none_returns_fallback(self):
        assert _normalize_hex_color(None, "#123456") == "#123456"

    def test_wrong_length_returns_fallback(self):
        # 3 chars (would need expansion)
        assert _normalize_hex_color("#FFF", "#ABCDEF") == "#ABCDEF"
        # 5 chars
        assert _normalize_hex_color("#FFFFF", "#ABCDEF") == "#ABCDEF"
        # 7 chars
        assert _normalize_hex_color("#FFFFFFF", "#ABCDEF") == "#ABCDEF"

    def test_invalid_chars_return_fallback(self):
        assert _normalize_hex_color("#GGGGGG", "#ABCDEF") == "#ABCDEF"
        assert _normalize_hex_color("#ZZ00AA", "#ABCDEF") == "#ABCDEF"

    def test_whitespace_stripped(self):
        assert _normalize_hex_color("  #FF00AA  ", "#000000") == "#FF00AA"

    def test_int_input_returns_fallback(self):
        # Int 16711680 = 0xFF0000, but str(int) = "16711680" (8 chars)
        # → wrong length → fallback returned
        assert _normalize_hex_color(16711680, "#ABCDEF") == "#ABCDEF"


@pytest.mark.unit
class TestToAssColor:
    """Convert #RRGGBB → ASS &HBBGGRR& format (BGR not RGB)."""

    def test_white(self):
        # #FFFFFF → BGR=FFFFFF → &H00FFFFFF
        assert _to_ass_color("#FFFFFF") == "&H00FFFFFF"

    def test_black(self):
        assert _to_ass_color("#000000") == "&H00000000"

    def test_red(self):
        # #FF0000 → BGR=0000FF → &H000000FF
        assert _to_ass_color("#FF0000") == "&H000000FF"

    def test_green(self):
        # #00FF00 → BGR=00FF00 → &H0000FF00
        assert _to_ass_color("#00FF00") == "&H0000FF00"

    def test_blue(self):
        # #0000FF → BGR=FF0000 → &H00FF0000
        assert _to_ass_color("#0000FF") == "&H00FF0000"

    def test_yellow(self):
        # #FFFF00 → BGR=00FFFF → &H0000FFFF
        assert _to_ass_color("#FFFF00") == "&H0000FFFF"

    def test_cyan(self):
        # #00FFFF → BGR=FFFF00 → &H00FFFF00
        assert _to_ass_color("#00FFFF") == "&H00FFFF00"

    def test_magenta(self):
        # #FF00FF → BGR=FF00FF → &H00FF00FF
        assert _to_ass_color("#FF00FF") == "&H00FF00FF"

    def test_empty_returns_default(self):
        assert _to_ass_color("") == "&H00000000"

    def test_invalid_length_returns_default(self):
        # Only 7 chars (1 too many) is invalid — returns default
        assert _to_ass_color("#FFFFFFF") == "&H00000000"

    def test_3_char_short_form_expanded(self):
        # #FFF → FFFFFF → &H00FFFFFF
        assert _to_ass_color("#FFF") == "&H00FFFFFF"
        # #F0A → FF00AA → BGR=AA00FF → &H00AA00FF
        assert _to_ass_color("#F0A") == "&H00AA00FF"

    def test_alpha_percent_to_byte(self):
        # 50% → round(255*50/100) = 128 = 0x80
        assert _to_ass_color("#FFFFFF", alpha_percent=50) == "&H80FFFFFF"
        # 25% → round(255*25/100) = 64 = 0x40
        assert _to_ass_color("#FFFFFF", alpha_percent=25) == "&H40FFFFFF"
        # 75% → round(255*75/100) = 191 = 0xBF
        assert _to_ass_color("#FFFFFF", alpha_percent=75) == "&HBFFFFFFF"

    def test_alpha_zero_default(self):
        # alpha=0 (default) → &H00 prefix
        assert _to_ass_color("#FF0000", alpha_percent=0) == "&H000000FF"

    def test_alpha_100_full(self):
        # alpha=100 → round(255*1.0) = 255 = 0xFF
        assert _to_ass_color("#FF0000", alpha_percent=100) == "&HFF0000FF"
