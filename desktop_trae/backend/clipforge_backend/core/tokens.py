"""Thai tokenization — pythainlp syllable_tokenize + word_tokenize."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def split_thai(text: str) -> list[str]:
    """Split Thai text into syllable/word chunks for subtitle line breaks.

    Falls back to char-level split if pythainlp is missing or fails.
    """
    text = (text or "").strip()
    if not text:
        return []
    try:
        from pythainlp.tokenize import syllable_tokenize
        chunks: list[str] = []
        for token in syllable_tokenize(text):
            t = token.strip()
            if t:
                chunks.append(t)
        if chunks:
            return chunks
    except Exception as e:
        logger.warning("pythainlp syllable_tokenize failed: %s — falling back", e)

    return [c for c in text if c.strip()]


def chunk_text_for_line(text: str, max_chars: int = 38) -> list[str]:
    """Group chunks into lines of <= max_chars, preferring natural breaks."""
    parts = split_thai(text)
    if not parts:
        return []
    lines: list[str] = []
    cur = ""
    for p in parts:
        if not cur:
            cur = p
        elif len(cur) + len(p) + 1 <= max_chars:
            cur = f"{cur} {p}"
        else:
            lines.append(cur)
            cur = p
    if cur:
        lines.append(cur)
    return lines
