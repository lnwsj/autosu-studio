"""L1 Unit: Thai text helpers (_group_tokens, _split_thai_segment_text, _approx_syllable_chunks_from_words)."""
from __future__ import annotations

import pytest

from app.core.engine.thai import (
    _group_tokens,
    _split_thai_segment_text,
    _approx_syllable_chunks_from_words,
)


@pytest.mark.unit
class TestGroupTokens:
    """Group a list of tokens into chunks of N each."""

    def test_perfect_fit(self):
        assert _group_tokens(["a", "b", "c", "d"], group_size=2, joiner=" ") == [
            "a b",
            "c d",
        ]

    def test_with_remainder(self):
        # 5 tokens, group_size=2 → 2+2+1
        assert _group_tokens(["a", "b", "c", "d", "e"], group_size=2, joiner=" ") == [
            "a b",
            "c d",
            "e",
        ]

    def test_empty_list(self):
        assert _group_tokens([], group_size=3, joiner=" ") == []

    def test_group_size_1(self):
        assert _group_tokens(["a", "b", "c"], group_size=1, joiner=" ") == [
            "a",
            "b",
            "c",
        ]

    def test_group_size_larger_than_list(self):
        # 3 tokens, group_size=10 → all in one group
        assert _group_tokens(["a", "b", "c"], group_size=10, joiner=" ") == [
            "a b c",
        ]

    def test_thai_with_space_joiner(self):
        tokens = ["สวัสดี", "ครับ", "ผม", "ชื่อ", "AI"]
        assert _group_tokens(tokens, group_size=2, joiner=" ") == [
            "สวัสดี ครับ",
            "ผม ชื่อ",
            "AI",
        ]

    def test_empty_joiner(self):
        # No separator — chars concatenated
        assert _group_tokens(["a", "b", "c"], group_size=2, joiner="") == [
            "ab",
            "c",
        ]

    def test_newline_joiner(self):
        assert _group_tokens(["a", "b", "c", "d"], group_size=2, joiner="\n") == [
            "a\nb",
            "c\nd",
        ]


@pytest.mark.unit
class TestSplitThaiSegmentText:
    """Split Thai text into chunks of max N characters."""

    def test_short_text_unchanged(self):
        assert _split_thai_segment_text("สวัสดี", max_chars=20) == ["สวัสดี"]

    def test_exact_fit(self):
        text = "12345"
        assert _split_thai_segment_text(text, max_chars=5) == ["12345"]

    def test_splits_long_text(self):
        text = "สวัสดีครับผมชื่อAI"  # 13 chars
        result = _split_thai_segment_text(text, max_chars=5)
        assert len(result) >= 2
        assert "".join(result) == text

    def test_empty_string(self):
        assert _split_thai_segment_text("", max_chars=10) == []

    def test_preserves_content(self):
        text = "ขอบคุณครับสำหรับข้อมูล"
        chunks = _split_thai_segment_text(text, max_chars=5)
        assert "".join(chunks) == text
        for chunk in chunks:
            assert len(chunk) <= 5


@pytest.mark.unit
class TestApproxSyllableChunksFromWords:
    """Approximate syllable chunking (Thai has no spaces between words)."""

    def test_empty_words(self):
        assert _approx_syllable_chunks_from_words([], max_syllables=3) == []

    def test_short_words_returns_one_chunk(self):
        words = ["สวัสดี", "ครับ"]
        result = _approx_syllable_chunks_from_words(words, max_syllables=10)
        # Source joins with "" (no space) not " "
        assert result == ["สวัสดีครับ"]

    def test_splits_at_max_syllables(self):
        words = ["a", "b", "c", "d", "e", "f"]
        result = _approx_syllable_chunks_from_words(words, max_syllables=2)
        # Should produce multiple chunks
        assert len(result) >= 2

    def test_max_syllables_one(self):
        words = ["a", "b", "c", "d"]
        result = _approx_syllable_chunks_from_words(words, max_syllables=1)
        # Each chunk should have ~1 word
        assert len(result) >= 3

    def test_thai_words(self):
        words = ["สวัสดี", "ครับ", "ผม", "ชื่อ", "เอไอ"]
        result = _approx_syllable_chunks_from_words(words, max_syllables=2)
        assert all(isinstance(chunk, str) for chunk in result)
        # Source joins with "" (no space)
        joined = "".join(result)
        for word in words:
            assert word in joined
