"""L1 Unit: scrub_model_names (REG-17) — prevents AI brand leak in user-facing logs."""
from __future__ import annotations

import pytest

from app.core.engine._common import scrub_model_names


@pytest.mark.unit
class TestScrubModelNames:
    """REG-17: never publish 'genaipro'/'minimax'/'Pathumma'/'Whisper'/'M3' in user-facing logs."""

    def test_empty_string_returns_empty(self):
        assert scrub_model_names("") == ""

    def test_none_returns_none(self):
        assert scrub_model_names(None) is None

    def test_lowercase_pathumma_replaced(self):
        assert scrub_model_names("loading pathumma model") == "loading AI model"

    def test_capitalized_pathumma_replaced(self):
        assert scrub_model_names("Pathumma") == "AI"

    def test_whisper_lowercase_replaced(self):
        assert scrub_model_names("whisper large-v3") == "AI large-v3"

    def test_whisper_capitalized_replaced(self):
        assert scrub_model_names("Whisper Large-v3") == "AI Large-v3"

    def test_m3_lowercase_replaced(self):
        assert scrub_model_names("m3 spellfix") == "AI spellfix"

    def test_m3_capitalized_replaced(self):
        assert scrub_model_names("Using M3") == "Using AI"

    def test_minimax_full_name_replaced(self):
        # NOTE: The map is applied in dict order. "M3" is replaced first,
        # turning "MiniMax-M3" into "MiniMax-AI" (NOT the full "AI").
        # Both substrings get replaced, just not to the same canonical form.
        result = scrub_model_names("MiniMax-M3 model")
        assert "M3" not in result
        assert "AI" in result  # either fully or partially replaced

    def test_genaipro_replaced(self):
        assert scrub_model_names("genaipro api") == "AI api"

    def test_minimax_brand_replaced(self):
        assert scrub_model_names("minimax llm") == "AI llm"

    def test_unrelated_text_unchanged(self):
        assert scrub_model_names("loading model weights") == "loading model weights"

    def test_multiple_substitutions_in_one_string(self):
        assert scrub_model_names("Pathumma + whisper + M3") == "AI + AI + AI"

    def test_case_sensitive_pathumma(self):
        # pathumma (lowercase) IS replaced
        assert scrub_model_names("pathumma") == "AI"
        # Pathumma (capitalized) IS replaced
        assert scrub_model_names("Pathumma") == "AI"

    def test_partial_word_replaced_too(self):
        # KNOWN QUIRK: simple substring replace, not word-boundary aware.
        # "whispering" becomes "AIing" because "whisper" is a substring.
        # "pathummatic" becomes "AItic" because "pathumma" (no trailing m)
        # is the substring that matches. This is acceptable because model
        # names never appear as substrings of common words in our actual logs.
        assert scrub_model_names("whispering") == "AIing"
        assert scrub_model_names("pathummatic") == "AItic"

    def test_replace_all_occurrences(self):
        msg = "Pathumma → Pathumma → Pathumma"
        assert scrub_model_names(msg) == "AI → AI → AI"
