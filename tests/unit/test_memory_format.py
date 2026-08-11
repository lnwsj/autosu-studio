"""L1 Unit: memory stats formatting (_format_mem)."""
from __future__ import annotations

import pytest

from app.core.engine._common import _format_mem


@pytest.mark.unit
class TestFormatMem:
    """Format memory stats dict for human display."""

    def test_empty_stats(self):
        assert _format_mem({}) == "no stats"

    def test_none_stats(self):
        assert _format_mem(None) == "no stats"

    def test_ram_only_no_gpu(self):
        stats = {"ram_mb": 1024, "gpu": []}
        assert _format_mem(stats) == "RAM=1024MB no-gpu"

    def test_with_gpu(self):
        stats = {
            "ram_mb": 2048,
            "gpu": [{"idx": 0, "free_mb": 4000, "total_mb": 6000}],
        }
        result = _format_mem(stats)
        assert "RAM=2048MB" in result
        assert "GPU[0]" in result
        assert "4000" in result
        assert "6000" in result

    def test_with_first_gpu_only(self):
        # Multiple GPUs: only first is shown
        stats = {
            "ram_mb": 1024,
            "gpu": [
                {"idx": 0, "free_mb": 4000, "total_mb": 6000},
                {"idx": 1, "free_mb": 8000, "total_mb": 16000},
            ],
        }
        result = _format_mem(stats)
        assert "GPU[0]" in result
        # Second GPU not in output
        assert "GPU[1]" not in result

    def test_zero_ram(self):
        stats = {"ram_mb": 0, "gpu": []}
        assert _format_mem(stats) == "RAM=0MB no-gpu"

    def test_default_ram_when_missing(self):
        # Missing 'ram_mb' key → defaults to 0
        stats = {"gpu": []}
        assert _format_mem(stats) == "RAM=0MB no-gpu"
