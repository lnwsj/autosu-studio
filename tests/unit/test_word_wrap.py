"""L1 Unit: word wrapping helpers (_wrap_words, _wrap_words_karaoke).

These take Whisper-style word-level timestamps and group them into cues.
"""
from __future__ import annotations

import pytest

from app.core.engine.thai import _wrap_words, _wrap_words_karaoke


@pytest.mark.unit
class TestWrapWords:
    """Group N words per line into cues (start, end, text)."""

    def test_empty_words(self):
        assert _wrap_words([], max_words_per_line=3) == []

    def test_single_word(self):
        words = [{"word": "hello", "start": 0.0, "end": 0.5}]
        result = _wrap_words(words, max_words_per_line=3)
        assert result == [(0.0, 0.5, "hello")]

    def test_three_words_one_line(self):
        words = [
            {"word": "a", "start": 0.0, "end": 0.5},
            {"word": "b", "start": 0.5, "end": 1.0},
            {"word": "c", "start": 1.0, "end": 1.5},
        ]
        result = _wrap_words(words, max_words_per_line=3)
        assert len(result) == 1
        assert result[0] == (0.0, 1.5, "a b c")

    def test_six_words_two_lines(self):
        words = [
            {"word": "a", "start": 0.0, "end": 0.5},
            {"word": "b", "start": 0.5, "end": 1.0},
            {"word": "c", "start": 1.0, "end": 1.5},
            {"word": "d", "start": 1.5, "end": 2.0},
            {"word": "e", "start": 2.0, "end": 2.5},
            {"word": "f", "start": 2.5, "end": 3.0},
        ]
        result = _wrap_words(words, max_words_per_line=3)
        assert len(result) == 2
        assert result[0] == (0.0, 1.5, "a b c")
        assert result[1] == (1.5, 3.0, "d e f")

    def test_uneven_split(self):
        # 5 words, max 3 per line → 3+2
        words = [
            {"word": "a", "start": 0.0, "end": 0.5},
            {"word": "b", "start": 0.5, "end": 1.0},
            {"word": "c", "start": 1.0, "end": 1.5},
            {"word": "d", "start": 1.5, "end": 2.0},
            {"word": "e", "start": 2.0, "end": 2.5},
        ]
        result = _wrap_words(words, max_words_per_line=3)
        assert len(result) == 2
        assert result[1] == (1.5, 2.5, "d e")

    def test_thai_words(self):
        words = [
            {"word": "สวัสดี", "start": 0.0, "end": 0.5},
            {"word": "ครับ", "start": 0.5, "end": 1.0},
            {"word": "ผม", "start": 1.0, "end": 1.5},
        ]
        result = _wrap_words(words, max_words_per_line=2)
        assert result[0] == (0.0, 1.0, "สวัสดี ครับ")
        assert result[1] == (1.0, 1.5, "ผม")

    def test_text_field_fallback(self):
        # Some sources use 'text' instead of 'word'
        words = [{"text": "hello", "start": 0.0, "end": 0.5}]
        result = _wrap_words(words, max_words_per_line=1)
        assert result == [(0.0, 0.5, "hello")]

    def test_missing_end_uses_default(self):
        # No 'end' → end = start + 0.2 (default)
        words = [{"word": "x", "start": 1.0}]  # no end
        result = _wrap_words(words, max_words_per_line=1)
        assert result[0] == (1.0, 1.2, "x")

    def test_max_words_per_line_1(self):
        words = [
            {"word": "a", "start": 0.0, "end": 0.5},
            {"word": "b", "start": 0.5, "end": 1.0},
        ]
        result = _wrap_words(words, max_words_per_line=1)
        assert len(result) == 2
        assert result[0] == (0.0, 0.5, "a")
        assert result[1] == (0.5, 1.0, "b")


@pytest.mark.unit
class TestWrapWordsKaraoke:
    """Karaoke mode: one word per cue (for word-by-word highlighting)."""

    def test_empty_words(self):
        assert _wrap_words_karaoke([], max_words_per_line=3) == []

    def test_one_word_per_cue(self):
        words = [
            {"word": "a", "start": 0.0, "end": 0.5},
            {"word": "b", "start": 0.5, "end": 1.0},
            {"word": "c", "start": 1.0, "end": 1.5},
        ]
        # max_words_per_line is ignored — always 1 per cue
        result = _wrap_words_karaoke(words, max_words_per_line=3)
        assert len(result) == 3
        assert result[0] == (0.0, 0.5, "a")
        assert result[1] == (0.5, 1.0, "b")
        assert result[2] == (1.0, 1.5, "c")

    def test_thai_karaoke(self):
        words = [
            {"word": "สวัสดี", "start": 0.0, "end": 0.5},
            {"word": "ครับ", "start": 0.5, "end": 1.0},
        ]
        result = _wrap_words_karaoke(words, max_words_per_line=1)
        assert result == [(0.0, 0.5, "สวัสดี"), (0.5, 1.0, "ครับ")]
