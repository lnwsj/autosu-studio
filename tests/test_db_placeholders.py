"""DB placeholder translation + statement splitting tests.

These verify the SQLite↔MySQL translation layer that lets the same SQL
work across both backends. Pure-function tests, no DB needed.

Run with:
    pytest tests/test_db_placeholders.py -v
"""
from __future__ import annotations

from app.db import _mysql_translate, _split_statements


def test_translate_simple_qmark():
    assert _mysql_translate("SELECT * FROM users WHERE id = ?") == \
        "SELECT * FROM users WHERE id = %s"


def test_translate_multiple_qmarks():
    sql = "INSERT INTO x (a, b, c) VALUES (?, ?, ?)"
    assert _mysql_translate(sql) == "INSERT INTO x (a, b, c) VALUES (%s, %s, %s)"


def test_translate_ignores_qmark_in_string_literal():
    sql = "INSERT INTO x (note) VALUES ('is this ok?')"
    assert _mysql_translate(sql) == "INSERT INTO x (note) VALUES ('is this ok?')"


def test_translate_ignores_qmark_in_double_quotes():
    sql = 'INSERT INTO x (note) VALUES ("question?")'
    assert _mysql_translate(sql) == 'INSERT INTO x (note) VALUES ("question?")'


def test_translate_ignores_qmark_in_backticks():
    sql = "SELECT `weird?col` FROM x"
    assert _mysql_translate(sql) == "SELECT `weird?col` FROM x"


def test_translate_empty():
    assert _mysql_translate("") == ""


def test_split_simple_statements():
    sql = "CREATE TABLE a (id INT); CREATE TABLE b (id INT);"
    parts = _split_statements(sql)
    assert len(parts) == 2
    assert "CREATE TABLE a" in parts[0]
    assert "CREATE TABLE b" in parts[1]


def test_split_respects_parens():
    sql = "INSERT INTO x VALUES (1, 'a;b'); INSERT INTO x VALUES (2, 'c');"
    parts = _split_statements(sql)
    # Semicolon inside parens should NOT split
    assert len(parts) == 2
    assert "1, 'a;b'" in parts[0]


def test_split_respects_string_literals():
    sql = "INSERT INTO x VALUES ('a;semicolon'); SELECT 1;"
    parts = _split_statements(sql)
    assert len(parts) == 2
    assert "a;semicolon" in parts[0]


def test_split_empty_skipped():
    sql = "SELECT 1;   ; SELECT 2;"
    parts = _split_statements(sql)
    assert len(parts) == 2


def test_split_no_trailing_semicolon():
    sql = "SELECT 1"
    parts = _split_statements(sql)
    assert len(parts) == 1


if __name__ == "__main__":
    import sys
    failures = 0
    tests = [
        test_translate_simple_qmark, test_translate_multiple_qmarks,
        test_translate_ignores_qmark_in_string_literal,
        test_translate_ignores_qmark_in_double_quotes,
        test_translate_ignores_qmark_in_backticks, test_translate_empty,
        test_split_simple_statements, test_split_respects_parens,
        test_split_respects_string_literals, test_split_empty_skipped,
        test_split_no_trailing_semicolon,
    ]
    for t in tests:
        try:
            t()
            print(f"  ok  {t.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"  FAIL {t.__name__}: {e}")
            sys.exit(1)
        except Exception as e:
            failures += 1
            print(f"  ERR  {t.__name__}: {e}")
            sys.exit(1)
    print(f"\n{len(tests)} passed, {failures} failed")