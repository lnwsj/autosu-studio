"""SRT/VTT serializer unit tests."""
from __future__ import annotations

from clipforge_backend.core.srt import cues_to_srt, cues_to_vtt


def test_srt_format():
    cues = [
        {"start": 0.0, "end": 2.5, "text": "Hello"},
        {"start": 2.5, "end": 5.0, "text": "World"},
    ]
    out = cues_to_srt(cues)
    assert "1\n00:00:00,000 --> 00:00:02,500\nHello\n" in out
    assert "2\n00:00:02,500 --> 00:00:05,000\nWorld\n" in out


def test_vtt_format():
    cues = [{"start": 1.0, "end": 3.0, "text": "ทดสอบ"}]
    out = cues_to_vtt(cues)
    assert out.startswith("WEBVTT")
    assert "00:00:01.000 --> 00:00:03.000" in out
    assert "ทดสอบ" in out


def test_empty_cues():
    assert cues_to_srt([]) == ""
    assert cues_to_vtt([]) == "WEBVTT\n"
