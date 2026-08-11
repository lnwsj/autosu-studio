"""L1 Unit: env var parsing helpers (_env_flag, _env_int, _env_float).

Note: These read os.getenv. We use monkeypatch to test cleanly.
"""
from __future__ import annotations

import pytest

from app.core.engine._common import _env_flag, _env_int, _env_float


@pytest.mark.unit
class TestEnvFlag:
    """Parse '1'/'true'/'yes'/'on' → True, anything else → False."""

    def test_unset_returns_default_false(self, monkeypatch):
        monkeypatch.delenv("TEST_FLAG_X", raising=False)
        assert _env_flag("TEST_FLAG_X") is False

    def test_unset_returns_explicit_default(self, monkeypatch):
        monkeypatch.delenv("TEST_FLAG_X", raising=False)
        assert _env_flag("TEST_FLAG_X", default="1") is True

    def test_1_is_true(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "1")
        assert _env_flag("TEST_FLAG") is True

    def test_true_is_true(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "true")
        assert _env_flag("TEST_FLAG") is True

    def test_yes_is_true(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "yes")
        assert _env_flag("TEST_FLAG") is True

    def test_on_is_true(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "on")
        assert _env_flag("TEST_FLAG") is True

    def test_0_is_false(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "0")
        assert _env_flag("TEST_FLAG") is False

    def test_no_is_false(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "no")
        assert _env_flag("TEST_FLAG") is False

    def test_false_is_false(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "false")
        assert _env_flag("TEST_FLAG") is False

    def test_case_insensitive(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "TRUE")
        assert _env_flag("TEST_FLAG") is True
        monkeypatch.setenv("TEST_FLAG", "Yes")
        assert _env_flag("TEST_FLAG") is True

    def test_whitespace_stripped(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "  yes  ")
        assert _env_flag("TEST_FLAG") is True

    def test_garbage_is_false(self, monkeypatch):
        monkeypatch.setenv("TEST_FLAG", "blah")
        assert _env_flag("TEST_FLAG") is False


@pytest.mark.unit
class TestEnvInt:
    """Parse env var to int. Returns default on invalid."""

    def test_unset_returns_default(self, monkeypatch):
        monkeypatch.delenv("TEST_INT", raising=False)
        assert _env_int("TEST_INT", 42) == 42

    def test_valid_int(self, monkeypatch):
        monkeypatch.setenv("TEST_INT", "123")
        assert _env_int("TEST_INT", 0) == 123

    def test_negative_int(self, monkeypatch):
        monkeypatch.setenv("TEST_INT", "-5")
        assert _env_int("TEST_INT", 0) == -5

    def test_zero(self, monkeypatch):
        monkeypatch.setenv("TEST_INT", "0")
        assert _env_int("TEST_INT", 99) == 0

    def test_invalid_returns_default(self, monkeypatch):
        monkeypatch.setenv("TEST_INT", "not-a-number")
        # Should not crash, returns default
        result = _env_int("TEST_INT", 99)
        assert result == 99  # whatever fallback behavior is

    def test_whitespace_stripped(self, monkeypatch):
        monkeypatch.setenv("TEST_INT", "  42  ")
        assert _env_int("TEST_INT", 0) == 42


@pytest.mark.unit
class TestEnvFloat:
    """Parse env var to float. Returns default on invalid."""

    def test_unset_returns_default(self, monkeypatch):
        monkeypatch.delenv("TEST_FLOAT", raising=False)
        assert _env_float("TEST_FLOAT", 3.14) == 3.14

    def test_valid_float(self, monkeypatch):
        monkeypatch.setenv("TEST_FLOAT", "2.5")
        assert _env_float("TEST_FLOAT", 0.0) == 2.5

    def test_int_string_works(self, monkeypatch):
        monkeypatch.setenv("TEST_FLOAT", "10")
        assert _env_float("TEST_FLOAT", 0.0) == 10.0

    def test_negative_float(self, monkeypatch):
        monkeypatch.setenv("TEST_FLOAT", "-1.5")
        assert _env_float("TEST_FLOAT", 0.0) == -1.5
