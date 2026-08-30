"""Test SQL placeholder translation logic (db.py).

Lock down behavior so future changes don't break edge cases:
  - ?  →  ?  (SQLite)
  - ?  →  %s (MySQL, in MySQL mode)
  - ?  inside string literals must NOT be translated
  - Filenames with ?, %, ' must be stored verbatim (not break SQL)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import _mysql_translate, _sqlite_qmark  # noqa: E402


def test_simple_qmark():
    assert _mysql_translate("SELECT * FROM t WHERE a = ?") == "SELECT * FROM t WHERE a = %s"
    assert _mysql_translate("SELECT * FROM t WHERE a = ? AND b = ?") == \
        "SELECT * FROM t WHERE a = %s AND b = %s"


def test_qmark_in_string_literal_not_translated():
    # The '?' inside the string literal must be preserved.
    sql = "SELECT * FROM t WHERE name = 'is it ok?'"
    out = _mysql_translate(sql)
    assert out == "SELECT * FROM t WHERE name = 'is it ok?'", f"got: {out}"


def test_qmark_in_double_quote_string():
    sql = 'SELECT "?" FROM t'
    out = _mysql_translate(sql)
    assert out == 'SELECT "?" FROM t', f"got: {out}"


def test_qmark_in_backtick_identifier():
    sql = "SELECT `weird?name` FROM t"
    out = _mysql_translate(sql)
    assert out == "SELECT `weird?name` FROM t", f"got: {out}"


def test_escaped_quote_in_string():
    # Escaped quotes must not flip the in-string state.
    sql = "SELECT 'it''s a ?' FROM t WHERE x = ?"
    out = _mysql_translate(sql)
    assert out == "SELECT 'it''s a ?' FROM t WHERE x = %s", f"got: {out}"


def test_sqlite_proxy_passthrough():
    # sqlite proxy should pass through cleanly when no ? in strings.
    sql = "SELECT * FROM t WHERE a = ?"
    assert _sqlite_qmark(sql) == sql


def test_sqlite_proxy_keeps_string_literal():
    sql = "SELECT * FROM t WHERE name = 'why?' AND id = ?"
    assert _sqlite_qmark(sql) == sql


def test_real_filename_with_special_chars():
    """Filenames with ', ?, %, " must not corrupt queries.

    This simulates how the engine stores user-supplied filenames.
    """
    dangerous_filename = "my video's '?' 100% \"ready\".mp4"
    sql = "INSERT INTO jobs (input_filename) VALUES (?)"
    # The %s version (MySQL)
    out_mysql = _mysql_translate(sql)
    assert "?" not in out_mysql.replace("VALUES (%s)", ""), f"placeholder leaked: {out_mysql}"
    # The placeholder translation never touches the param value (params are passed
    # separately) — translation only acts on the SQL template.
    assert out_mysql == "INSERT INTO jobs (input_filename) VALUES (%s)"


def test_unicode_in_string_literal():
    sql = "SELECT * FROM t WHERE label = 'ไทย ?'"
    out = _mysql_translate(sql)
    assert out == "SELECT * FROM t WHERE label = 'ไทย ?'", f"got: {out}"


def test_consecutive_qmarks():
    sql = "INSERT INTO t VALUES (?,?,?)"
    assert _mysql_translate(sql) == "INSERT INTO t VALUES (%s,%s,%s)"


def test_no_qmark_passthrough():
    sql = "SELECT 1"
    assert _mysql_translate(sql) == "SELECT 1"
    assert _sqlite_qmark(sql) == sql


def test_empty_string():
    assert _mysql_translate("") == ""
    assert _sqlite_qmark("") == ""


def test_sqlite_proxy_with_like_pattern():
    """LIKE patterns with literal % must NOT be converted."""
    sql = "SELECT * FROM t WHERE filename LIKE '%.mp4' AND id = ?"
    # ?-only proxy should pass through.
    assert _sqlite_qmark(sql) == sql


def test_sqlite_proxy_with_json_in_string():
    """JSON with ? inside string literal must NOT be corrupted."""
    sql = """UPDATE t SET meta = '{"q": "?"}' WHERE id = ?"""
    assert _sqlite_qmark(sql) == sql


def test_sqlite_proxy_unicode():
    sql = "SELECT * FROM t WHERE label = 'ภาษาไทย ?' AND id = ?"
    assert _sqlite_qmark(sql) == sql


def test_sqlite_proxy_escaped_quotes():
    sql = "INSERT INTO t (msg) VALUES ('it''s a ?')"
    assert _sqlite_qmark(sql) == sql


def test_sqlite_proxy_translates_mysql_to_qmark():
    """The whole point of the SQLite proxy: convert %s → ? for SQLite backend.

    Callers can pass either ? (already SQLite) or %s (MySQL-style) — the proxy
    normalizes both to ? so SQLite never sees %s.
    """
    sql = "SELECT * FROM t WHERE a = %s AND b = ?"
    out = _sqlite_qmark(sql)
    assert out == "SELECT * FROM t WHERE a = ? AND b = ?", f"got: {out}"


def test_sqlite_proxy_preserves_modulo_operator():
    """Literal % (LIKE pattern, modulo) must NOT be turned into ?.

    The two-pass implementation skips the 's' replacement only when followed by
    's'; other %chars stay intact.
    """
    sql = "SELECT * FROM t WHERE filename LIKE '%.mp4'"
    assert _sqlite_qmark(sql) == sql, f"got: {_sqlite_qmark(sql)}"


def test_sqlite_proxy_preserves_unicode_in_string():
    sql = "SELECT * FROM t WHERE label = 'ภาษาไทย %' AND id = ?"
    assert _sqlite_qmark(sql) == sql, f"got: {_sqlite_qmark(sql)}"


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