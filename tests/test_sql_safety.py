from nl2sql.db import _validate_readonly_sql


def test_allows_simple_select_and_trims_semicolon():
    sql = "SELECT id, name FROM users;"
    assert _validate_readonly_sql(sql) == "SELECT id, name FROM users"


def test_allows_cte_query():
    sql = "WITH x AS (SELECT 1 AS v) SELECT v FROM x"
    assert _validate_readonly_sql(sql) == sql


def test_rejects_empty_sql():
    try:
        _validate_readonly_sql("   ")
        assert False, "Expected ValueError for empty SQL"
    except ValueError as exc:
        assert "Empty SQL" in str(exc)


def test_rejects_multi_statement_payload():
    sql = "SELECT * FROM users; DROP TABLE users"
    try:
        _validate_readonly_sql(sql)
        assert False, "Expected ValueError for multi-statement SQL"
    except ValueError as exc:
        assert "one SQL statement" in str(exc)


def test_rejects_mutating_sql():
    try:
        _validate_readonly_sql("UPDATE users SET active = false")
        assert False, "Expected ValueError for mutating SQL"
    except ValueError as exc:
        assert "read-only" in str(exc) or "Mutation/DDL" in str(exc)
