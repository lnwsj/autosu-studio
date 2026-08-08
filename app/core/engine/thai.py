"""AutoSu engine — Thai-aware text chunking, word wrapping, timed split.

Public:
- _wrap_words / _wrap_words_karaoke — word-level grouping
- _group_tokens — token grouping
- _approx_syllable_chunks_from_words — syllable-based chunking
- _thai_segment_chunks / _split_thai_segment_text — segment text chunking
- _timed_split_segment / _timed_split_segment_karaoke — time-aware split
"""
from __future__ import annotations

import re
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import LogCallback
from .karaoke import _ass_raw_text, _is_ass_raw_text, _karaoke_ass_text, _strip_ass_raw_prefix
from .srt_ass import _normalize_text


def _wrap_words(words: list[dict[str, Any]], max_words_per_line: int) -> list[tuple[float, float, str]]:
    """Group word-level timestamps into multi-word cues."""
    cues: list[tuple[float, float, str]] = []
    n = len(words)
    for i in range(0, n, max_words_per_line):
        grp = words[i : i + max_words_per_line]
        if not grp:
            continue
        start = float(grp[0].get("start") or 0.0)
        end = float(grp[-1].get("end") or start + 0.2)
        text = " ".join(_normalize_text(w.get("word") or w.get("text")) for w in grp)
        cues.append((start, end, text))
    return cues


def _wrap_words_karaoke(words: list[dict[str, Any]], max_words_per_line: int) -> list[tuple[float, float, str]]:
    """Group word-level timestamps into karaoke cues (one word per cue)."""
    cues: list[tuple[float, float, str]] = []
    for w in words:
        start = float(w.get("start") or 0.0)
        end = float(w.get("end") or start + 0.2)
        text = _normalize_text(w.get("word") or w.get("text"))
        cues.append((start, end, text))
    return cues


def _group_tokens(tokens: list[str], group_size: int, joiner: str) -> list[str]:
    """Group N tokens together with a joiner."""
    return [joiner.join(tokens[i : i + group_size]) for i in range(0, len(tokens), group_size)]


def _approx_syllable_chunks_from_words(words: list[str], max_syllables: int) -> list[str]:
    """Rough syllable-based chunking for Thai."""
    chunks: list[str] = []
    buf: list[str] = []
    syll = 0
    for w in words:
        w_syll = max(1, len(w) // 2)
        if syll + w_syll > max_syllables and buf:
            chunks.append("".join(buf))
            buf = [w]
            syll = w_syll
        else:
            buf.append(w)
            syll += w_syll
    if buf:
        chunks.append("".join(buf))
    return chunks


def _thai_segment_chunks(text: str, settings: AutoSuSettings, log: LogCallback) -> list[str]:
    """Split Thai text into readable chunks (1-3 words each, by syllable count)."""
    text = _normalize_text(text)
    if not text:
        return []
    max_syllables = max(1, int(getattr(settings, "max_syllables_per_line", 4) or 4))
    max_chars = max(8, int(getattr(settings, "max_chars_per_line", 24) or 24))
    # Tokenize: split on whitespace + Thai word boundaries
    tokens = re.findall(r"\S+", text)
    if not tokens:
        return [text]
    chunks: list[str] = []
    cur: list[str] = []
    cur_syll = 0
    cur_chars = 0
    for tok in tokens:
        tok_syll = max(1, len(tok) // 2)
        if (cur and (cur_syll + tok_syll > max_syllables or cur_chars + len(tok) + 1 > max_chars)):
            chunks.append(" ".join(cur))
            cur = [tok]
            cur_syll = tok_syll
            cur_chars = len(tok)
        else:
            cur.append(tok)
            cur_syll += tok_syll
            cur_chars += len(tok) + 1
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _split_thai_segment_text(text: str, max_chars: int) -> list[str]:
    """Hard-split text by max_chars (used as fallback)."""
    text = _normalize_text(text)
    if len(text) <= max_chars:
        return [text] if text else []
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def _timed_split_segment(
    start: float,
    end: float,
    chunks: list[str],
    max_units_per_line: int = 4,
) -> list[tuple[float, float, str]]:
    """Distribute text chunks across the time range, grouped by max_units_per_line."""
    cues: list[tuple[float, float, str]] = []
    n = len(chunks)
    if n == 0:
        return cues
    dur = max(0.2, float(end) - float(start))
    slot = dur / n
    times: list[tuple[float, float]] = []
    cur = float(start)
    for i in range(n):
        next_t = float(end) if i == n - 1 else cur + slot
        next_t = max(next_t, cur + 0.05)
        times.append((cur, next_t))
        cur = next_t
    for i in range(0, n, max_units_per_line):
        grp = chunks[i : i + max_units_per_line]
        if not grp:
            continue
        s = times[i][0]
        e = times[min(i + max_units_per_line - 1, n - 1)][1]
        if e - s < 0.2:
            e = s + 0.2
        cues.append((s, e, " ".join(grp)))
    return cues


def _timed_split_segment_karaoke(
    start: float,
    end: float,
    chunks: list[str],
    max_units_per_line: int = 3,
) -> list[tuple[float, float, str]]:
    """Same as _timed_split_segment but for karaoke (1 unit per cue)."""
    cues: list[tuple[float, float, str]] = []
    n = len(chunks)
    if n == 0:
        return cues
    dur = max(0.2, float(end) - float(start))
    slot = dur / n
    parts: list[tuple[float, float, str]] = []
    cur = float(start)
    for i, chunk in enumerate(chunks):
        next_t = float(end) if i == n - 1 else cur + slot
        next_t = max(next_t, cur + 0.05)
        parts.append((cur, next_t, chunk))
        cur = next_t
    for i in range(0, n, max_units_per_line):
        grp = parts[i : i + max_units_per_line]
        if not grp:
            continue
        s = grp[0][0]
        e = max(grp[-1][1], grp[0][0] + 0.2)
        text = _karaoke_ass_text(grp, separator=" ")
        cues.append((s, e, _ass_raw_text(text)))
    return cues
