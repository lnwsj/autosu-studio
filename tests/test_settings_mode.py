"""Test settings dataclass + mode → model mapping + JSON roundtrip."""
from app.core.autosu_settings import AutoSuSettings, _MODE_TO_MODEL


def test_mode_accuracy_maps_to_pathumma():
    s = AutoSuSettings.from_dict({"mode": "accuracy"})
    assert s.mode == "accuracy"
    assert s.model_name == "pathumma"


def test_mode_speed_maps_to_medium():
    s = AutoSuSettings.from_dict({"mode": "speed"})
    assert s.mode == "speed"
    assert s.model_name == "medium"


def test_mode_auto_defaults_to_pathumma():
    s = AutoSuSettings.from_dict({"mode": "auto"})
    assert s.mode == "auto"
    assert s.model_name == "pathumma"


def test_unknown_mode_falls_back_to_accuracy():
    s = AutoSuSettings.from_dict({"mode": "turbo"})
    assert s.mode == "accuracy"
    assert s.model_name == "pathumma"


def test_empty_mode_falls_back_to_accuracy():
    s = AutoSuSettings.from_dict({})
    assert s.mode == "accuracy"
    assert s.model_name == "pathumma"


def test_model_name_hidden_in_dict_output():
    s = AutoSuSettings.from_dict({"mode": "speed"})
    d = s.to_dict()
    # model_name is internal; the dict should still have it (engine reads it)
    # but it's not exposed via the Pydantic schema.
    assert "model_name" in d
    assert d["model_name"] == "medium"


def test_audio_polish_always_on():
    s = AutoSuSettings.from_dict({"mode": "accuracy"})
    assert s.audio_polish is True
    s2 = AutoSuSettings.from_dict({"mode": "speed"})
    assert s2.audio_polish is True


def test_api_key_roundtrip():
    s = AutoSuSettings.from_dict({"mode": "accuracy", "audio_polish_api_key": "sk-test-1234"})
    assert s.audio_polish_api_key == "sk-test-1234"
    # Roundtrip via dict
    d = s.to_dict()
    s2 = AutoSuSettings.from_dict(d)
    assert s2.audio_polish_api_key == "sk-test-1234"
    assert s2.mode == "accuracy"


def test_subtitle_template_id_normalized():
    s = AutoSuSettings.from_dict({"subtitle_template_id": "Yellow-Pop"})
    # hyphens get replaced with underscores; falls back to "default" if unknown
    assert s.subtitle_template_id in ("yellow_pop", "default")


def test_template_id_unknown_falls_back_to_default():
    s = AutoSuSettings.from_dict({"subtitle_template_id": "totally_made_up_template"})
    assert s.subtitle_template_id == "default"


def test_position_clamped():
    s = AutoSuSettings.from_dict({"position_percent": 150})
    assert s.position_percent == 100
    assert s.position == "bottom"


def test_position_top_via_low_percent():
    s = AutoSuSettings.from_dict({"position_percent": 10})
    assert s.position == "top"


def test_font_size_clamped_to_min():
    s = AutoSuSettings.from_dict({"font_size": 5})
    assert s.font_size == 18  # min


def test_max_words_clamped():
    s = AutoSuSettings.from_dict({"max_words_per_line": 99})
    assert s.max_words_per_line == 20  # max


def test_color_normalization():
    s = AutoSuSettings.from_dict({"font_color": "0xff00ff"})
    assert s.font_color == "#FF00FF"
    s2 = AutoSuSettings.from_dict({"font_color": ""})
    assert s2.font_color == "#FFFFFF"  # fallback