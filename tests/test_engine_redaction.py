"""Test the engine's VRAM-aware model selection + log redaction layer."""
import pytest


def test_vram_pick_no_fallback_when_enough_memory():
    """If free VRAM is huge, no fallback should trigger."""
    from app.core.autosu_engine import _pick_model_for_vram
    model, note = _pick_model_for_vram('pathumma', 10240)  # 10 GB free
    assert model == 'pathumma'
    assert note == ''


def test_vram_pick_falls_back_to_balanced_label():
    """If free VRAM is low, fall back to medium + label 'balanced'."""
    from app.core.autosu_engine import _pick_model_for_vram
    # 2.5 GB free — enough for medium (2089+350=2439) but not pathumma (2929+350=3279)
    model, note = _pick_model_for_vram('pathumma', 2500)
    assert model != 'pathumma', f'should fallback, got {model}'
    assert 'balanced' in note, f'note must use generic label, got: {note!r}'
    # Verify no internal model names leak into the note.
    for forbidden in ['Pathumma', 'Whisper', 'M3', 'minimax']:
        assert forbidden not in note, f'leaked: {forbidden} in {note!r}'


def test_vram_pick_no_safe_model_returns_tiny():
    """If VRAM is too low for everything, returns 'tiny' as last resort."""
    from app.core.autosu_engine import _pick_model_for_vram
    model, note = _pick_model_for_vram('pathumma', 500)
    assert model == 'tiny'
    assert 'no safe model' in note


def test_log_redaction_strips_internal_names():
    from app.core.autosu_engine import make_redacting_log
    logs = []
    redacted = make_redacting_log(lambda m: logs.append(m))
    redacted('[AutoSu] Pathumma engine loaded ok (3 params)')
    redacted('[AutoSu] minimax spell-fix done: changed=1/5')
    assert len(logs) == 2
    for msg in logs:
        for forbidden in ['Pathumma', 'Whisper', 'minimax', 'M3', 'spell-fix']:
            assert forbidden not in msg, f'leaked {forbidden!r} in {msg!r}'


def test_log_redaction_keeps_safe_strings():
    from app.core.autosu_engine import make_redacting_log
    logs = []
    redacted = make_redacting_log(lambda m: logs.append(m))
    redacted('[AutoSu] auto-fallback to balanced engine (2089 MB)')
    redacted('[AutoSu] VRAM free=2462 MB total=3072 MB')
    assert any('auto-fallback' in l for l in logs)
    assert any('VRAM free' in l for l in logs)


def test_log_redaction_handles_none():
    from app.core.autosu_engine import make_redacting_log
    logs = []
    redacted = make_redacting_log(lambda m: logs.append(m))
    redacted("")  # empty string
    redacted(None)  # type: ignore[arg-type]
    # Should not crash. May or may not append.
    assert isinstance(logs, list)


def test_log_redaction_handles_unicode():
    from app.core.autosu_engine import make_redacting_log
    logs = []
    redacted = make_redacting_log(lambda m: logs.append(m))
    redacted('[AutoSu] ไทย Pathumma 日本語 ✓')
    # Thai/Japanese stay; only provider names scrubbed.
    assert any('ไทย' in l for l in logs)
    assert any('日本語' in l for l in logs)
    assert not any('Pathumma' in l for l in logs)