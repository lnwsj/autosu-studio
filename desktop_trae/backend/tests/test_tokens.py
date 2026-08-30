"""Thai tokenizer tests."""
from __future__ import annotations

from clipforge_backend.core.tokens import chunk_text_for_line, split_thai


def test_split_thai_empty():
    assert split_thai("") == []


def test_split_thai_basic():
    out = split_thai("สวัสดีครับ")
    assert len(out) >= 2
    assert all(len(p) > 0 for p in out)


def test_chunk_lines():
    out = chunk_text_for_line("สวัสดีครับ�มชื่อภูมินะครับยินดีที่ได้รู้จัก", max_chars=20)
    assert len(out) >= 1
    for line in out:
        assert len(line) <= 20
