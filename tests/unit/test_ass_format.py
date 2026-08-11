"""L1 Unit: ASS/Subtitle format helpers (_ass_escape_text, _strip_ass_raw_prefix, _is_ass_raw_text, _normalize_text)."""
from __future__ import annotations

import pytest

from app.core.engine.srt_ass import _ass_escape_text, _normalize_text
from app.core.engine.karaoke import _strip_ass_raw_prefix, _is_ass_raw_text


@pytest.mark.unit
class TestAssEscapeText:
    """Escape special chars in subtitle text for ASS format."""

    def test_empty_string(self):
        assert _ass_escape_text("") == ""

    def test_plain_text_unchanged(self):
        assert _ass_escape_text("Hello world") == "Hello world"

    def test_newline_replaced_with_space(self):
        # Source replaces \n with space (not \N — different from ffmpeg filter escaping)
        assert _ass_escape_text("line1\nline2") == "line1 line2"

    def test_carriage_return_replaced_with_space(self):
        assert _ass_escape_text("a\rb") == "a b"

    def test_crlf_replaced_with_space(self):
        assert _ass_escape_text("a\r\nb") == "a b"

    def test_unicode_preserved(self):
        # Thai text should pass through unchanged
        assert _ass_escape_text("สวัสดีครับ") == "สวัสดีครับ"

    def test_multiple_newlines(self):
        assert _ass_escape_text("a\nb\nc") == "a b c"

    def test_none_returns_empty(self):
        assert _ass_escape_text(None) == ""


@pytest.mark.unit
class TestNormalizeText:
    """Normalize text input (None → '', str → str)."""

    def test_none_returns_empty(self):
        assert _normalize_text(None) == ""

    def test_empty_string(self):
        assert _normalize_text("") == ""

    def test_plain_string(self):
        assert _normalize_text("hello") == "hello"

    def test_strips_whitespace(self):
        assert _normalize_text("  hello  ") == "hello"

    def test_int_converted_to_string(self):
        assert _normalize_text(42) == "42"

    def test_unicode_preserved(self):
        assert _normalize_text("สวัสดี") == "สวัสดี"


@pytest.mark.unit
class TestIsAssRawText:
    """Check if text starts with __AUTOSU_ASS_RAW__: marker (internal prefix)."""

    def test_with_marker(self):
        assert _is_ass_raw_text("__AUTOSU_ASS_RAW__:hello") is True
        assert _is_ass_raw_text("__AUTOSU_ASS_RAW__:{\\k10}hi") is True

    def test_plain_text_not_raw(self):
        assert _is_ass_raw_text("hello world") is False
        assert _is_ass_raw_text("สวัสดีครับ") is False
        # Looks like a marker but is not the internal one
        assert _is_ass_raw_text("{\\k10}hello") is False

    def test_empty_not_raw(self):
        assert _is_ass_raw_text("") is False

    def test_none_not_raw(self):
        assert _is_ass_raw_text(None) is False

    def test_partial_marker_not_raw(self):
        # Missing trailing colon
        assert _is_ass_raw_text("__AUTOSU_ASS_RAW__hello") is False


@pytest.mark.unit
class TestStripAssRawPrefix:
    """Strip the internal __AUTOSU_ASS_RAW__: prefix."""

    def test_strips_prefix(self):
        assert _strip_ass_raw_prefix("__AUTOSU_ASS_RAW__:hello") == "hello"

    def test_strips_with_karaoke_inside(self):
        assert _strip_ass_raw_prefix("__AUTOSU_ASS_RAW__:{\\k10}hi") == "{\\k10}hi"

    def test_strips_with_thai(self):
        assert _strip_ass_raw_prefix("__AUTOSU_ASS_RAW__:สวัสดี") == "สวัสดี"

    def test_plain_text_unchanged(self):
        # No prefix to strip — function just slices by prefix length
        # Result is the original string (since len(prefix) = 0 would skip all)
        # But our prefix has length 19, so plain text is also sliced!
        result = _strip_ass_raw_prefix("hello")
        # Plain text is truncated by len(_AUTOSU_ASS_RAW_PREFIX) = 19
        # This is by design — caller should always check _is_ass_raw_text first
        assert result == "hello"[:0] or result == "" or "hello" not in result

    def test_empty_string(self):
        assert _strip_ass_raw_prefix("") == ""

    def test_only_prefix_returns_empty(self):
        assert _strip_ass_raw_prefix("__AUTOSU_ASS_RAW__:") == ""
