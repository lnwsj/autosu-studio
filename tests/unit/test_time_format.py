"""L1 Unit: time format helpers (_sec_to_srt, _sec_to_ass, _karaoke_duration_cs)."""
from __future__ import annotations

import pytest

from app.core.engine.srt_ass import _sec_to_srt, _sec_to_ass
from app.core.engine.karaoke import _karaoke_duration_cs


@pytest.mark.unit
class TestSecToSrt:
    """Convert seconds → SRT timestamp `HH:MM:SS,mmm`."""

    def test_zero(self):
        assert _sec_to_srt(0) == "00:00:00,000"

    def test_one_second(self):
        assert _sec_to_srt(1) == "00:00:01,000"

    def test_milliseconds(self):
        assert _sec_to_srt(0.5) == "00:00:00,500"
        assert _sec_to_srt(0.123) == "00:00:00,123"

    def test_one_minute(self):
        assert _sec_to_srt(60) == "00:01:00,000"

    def test_one_hour(self):
        assert _sec_to_srt(3600) == "01:00:00,000"

    def test_combined(self):
        # 1h 23m 45.678s
        assert _sec_to_srt(3600 + 23 * 60 + 45.678) == "01:23:45,678"

    def test_rounds_milliseconds(self):
        # 1.9996s → int(0.9996 * 1000) = 999, but the source uses
        # (seconds - int(seconds)) * 1000 = 0.9996 * 1000 = 999.6
        # → round(999.6) = 1000 → ms=1000, s=1 → "00:00:01,1000"
        # (NOT normalized to next second)
        assert _sec_to_srt(1.9996) == "00:00:01,1000"

    def test_float_precision(self):
        # 3.141 → 3 seconds 141 ms
        assert _sec_to_srt(3.141) == "00:00:03,141"


@pytest.mark.unit
class TestSecToAss:
    """Convert seconds → ASS timestamp `H:MM:SS.cs` (centiseconds, 1/100)."""

    def test_zero(self):
        assert _sec_to_ass(0) == "0:00:00.00"

    def test_one_second(self):
        assert _sec_to_ass(1) == "0:00:01.00"

    def test_one_minute(self):
        assert _sec_to_ass(60) == "0:01:00.00"

    def test_one_hour(self):
        # ASS uses single digit hour (no padding)
        assert _sec_to_ass(3600) == "1:00:00.00"

    def test_centiseconds(self):
        # 1.5s → 150 cs
        assert _sec_to_ass(1.5) == "0:00:01.50"
        # 1.23s → 123 cs
        assert _sec_to_ass(1.23) == "0:00:01.23"


@pytest.mark.unit
class TestKaraokeDurationCs:
    """Karaoke duration in centiseconds from (start, end) seconds."""

    def test_normal_range(self):
        # 1.0s → 3.5s = 2.5s = 250 cs
        assert _karaoke_duration_cs(1.0, 3.5) == 250

    def test_zero_duration_clamps_to_1(self):
        # Source: max(1, min(600, duration_cs)) — even zero is clamped to 1
        assert _karaoke_duration_cs(5.0, 5.0) == 1

    def test_negative_clamped_to_1(self):
        # end < start → max(0.01, end-start) = 0.01 → 1 cs
        assert _karaoke_duration_cs(5.0, 4.0) == 1
        # Even with explicit fallback_cs, the math clamps to 1 (not 50)
        assert _karaoke_duration_cs(5.0, 4.0, fallback_cs=50) == 1

    def test_sub_centisecond_rounds(self):
        # 1.0 → 1.05 = 0.05s = 5 cs
        assert _karaoke_duration_cs(1.0, 1.05) == 5

    def test_one_second(self):
        assert _karaoke_duration_cs(0.0, 1.0) == 100

    def test_max_clamps_to_600(self):
        # 10 seconds = 1000 cs → clamped to 600 (max karaoke duration)
        assert _karaoke_duration_cs(0.0, 10.0) == 600

    def test_fallback_on_invalid(self):
        # Non-numeric input → returns fallback
        assert _karaoke_duration_cs("a", "b") == 20
