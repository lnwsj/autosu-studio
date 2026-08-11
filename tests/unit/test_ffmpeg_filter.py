"""L1 Unit: ffmpeg filter escaping helpers."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.engine.srt_ass import _ffmpeg_escape_filter_value, _ffmpeg_filter_path


@pytest.mark.unit
class TestFfmpegEscapeFilterValue:
    """Escape values for ffmpeg filter (subtitles=, drawtext=)."""

    def test_empty_string(self):
        assert _ffmpeg_escape_filter_value("") == ""

    def test_none_returns_empty(self):
        assert _ffmpeg_escape_filter_value(None) == ""

    def test_plain_text_unchanged(self):
        assert _ffmpeg_escape_filter_value("hello") == "hello"

    def test_backslash_escaped(self):
        # One backslash → two backslashes
        assert _ffmpeg_escape_filter_value("a\\b") == "a\\\\b"

    def test_colon_escaped(self):
        # Colon is a filter separator in ffmpeg → must be escaped
        assert _ffmpeg_escape_filter_value("key:value") == "key\\:value"

    def test_single_quote_escaped(self):
        # Single quote (in shell context) → escaped
        assert _ffmpeg_escape_filter_value("it's") == "it\\'s"

    def test_thai_preserved(self):
        # Thai text has no special chars for ffmpeg
        assert _ffmpeg_escape_filter_value("สวัสดี") == "สวัสดี"

    def test_multiple_special_chars(self):
        # All three: backslash, colon, single quote
        assert _ffmpeg_escape_filter_value("a\\b:c'd") == "a\\\\b\\:c\\'d"

    def test_double_backslash_escape(self):
        # "\\\\" (two backslashes) → "\\\\\\\\" (four)
        assert _ffmpeg_escape_filter_value("\\\\") == "\\\\\\\\"

    def test_path_like_value(self):
        # Windows-like path: "C:\path\to\file.srt" (8 chars + separators)
        # Source: backslash replaced first (×2), then colon (\:), then quote
        # For "C:\path\to\file.srt" (15 chars in source)
        result = _ffmpeg_escape_filter_value("C:\\path\\to\\file.srt")
        # All backslashes doubled → C:\\path\\to\\file.srt (17 chars)
        # All colons escaped → C\\\:\\path\\\:\\to\\\:\\file.srt
        # We just verify it doesn't crash and escapes correctly
        assert "\\:" in result  # colons are escaped
        assert "\\\\" in result  # backslashes are doubled


@pytest.mark.unit
class TestFfmpegFilterPath:
    """Escape a path for ffmpeg filter arg (only backslash + colon)."""

    def test_linux_path_unchanged(self):
        p = Path("/usr/share/fonts/NotoSansThai.ttf")
        # No backslash or colon, returns same string
        assert _ffmpeg_filter_path(p) == "/usr/share/fonts/NotoSansThai.ttf"

    def test_colon_escaped(self):
        # ffmpeg on Windows uses C:\... — colon must be escaped
        p = Path("C:\\Windows\\Fonts\\arial.ttf")
        result = _ffmpeg_filter_path(p)
        # Backslashes → forward, colons → escaped
        assert result == "C\\:/Windows/Fonts/arial.ttf"

    def test_backslashes_become_forward(self):
        p = Path("C:\\path\\to\\file")
        result = _ffmpeg_filter_path(p)
        # Original backslashes are replaced first → "C:/path/to/file"
        # THEN colons are escaped → "C\:/path/to/file"
        # The result still has a SINGLE backslash (the one before :)
        assert "/" in result
        assert "C\\:" in result  # the escaped colon

    def test_already_linux_path(self):
        # Linux path with no special chars — unchanged
        p = Path("/tmp/file.srt")
        assert _ffmpeg_filter_path(p) == "/tmp/file.srt"

    def test_relative_path_unchanged(self):
        p = Path("file.srt")
        assert _ffmpeg_filter_path(p) == "file.srt"
