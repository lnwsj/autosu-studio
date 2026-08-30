"""Test the ContextVar-based per-job AI polish API key isolation.

This protects against the regression where the engine mutated `os.environ`
to inject the per-user key, leaking it across concurrent requests/jobs.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def setup():
    import os
    os.environ.pop("MINIMAX_API_KEY", None)


def test_default_empty_when_no_env_and_no_contextvar():
    setup()
    from app.core.autosu_engine import _resolve_polish_key
    assert _resolve_polish_key() == ""


def test_env_var_used_when_contextvar_unset():
    setup()
    import os
    os.environ["MINIMAX_API_KEY"] = "sk-from-env-1234"
    from app.core.autosu_engine import _resolve_polish_key
    assert _resolve_polish_key() == "sk-from-env-1234"


def test_contextvar_overrides_env():
    setup()
    import os
    os.environ["MINIMAX_API_KEY"] = "sk-from-env-1234"
    from app.core.autosu_engine import _CURRENT_POLISH_KEY, _resolve_polish_key
    token = _CURRENT_POLISH_KEY.set("sk-from-contextvar-5678")
    try:
        assert _resolve_polish_key() == "sk-from-contextvar-5678"
    finally:
        _CURRENT_POLISH_KEY.reset(token)
    # After reset, env value is visible again.
    assert _resolve_polish_key() == "sk-from-env-1234"


def test_contextvar_isolated_per_task():
    """Concurrent tasks (each with their own ContextVar) don't see each other's keys.

    Simulates two jobs running in parallel via asyncio.create_task.
    """
    import asyncio
    setup()
    from app.core.autosu_engine import _CURRENT_POLISH_KEY, _resolve_polish_key

    async def job_a():
        token = _CURRENT_POLISH_KEY.set("key-A")
        try:
            await asyncio.sleep(0.01)
            return _resolve_polish_key()
        finally:
            _CURRENT_POLISH_KEY.reset(token)

    async def job_b():
        token = _CURRENT_POLISH_KEY.set("key-B")
        try:
            await asyncio.sleep(0.01)
            return _resolve_polish_key()
        finally:
            _CURRENT_POLISH_KEY.reset(token)

    async def main():
        results = await asyncio.gather(job_a(), job_b())
        return results

    out = asyncio.run(main())
    assert sorted(out) == ["key-A", "key-B"], f"isolation broken: {out}"


def test_whitespace_only_contextvar_treated_as_empty():
    setup()
    from app.core.autosu_engine import _CURRENT_POLISH_KEY, _resolve_polish_key
    token = _CURRENT_POLISH_KEY.set("   ")  # whitespace
    try:
        assert _resolve_polish_key() == ""
    finally:
        _CURRENT_POLISH_KEY.reset(token)


if __name__ == "__main__":
    import traceback
    fns = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    passed = failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS {fn.__name__}")
            passed += 1
        except Exception:
            failed += 1
            print(f"  FAIL {fn.__name__}")
            traceback.print_exc()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)