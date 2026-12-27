"""Tests unitaires du garde-fou SQL lecture seule."""

import pytest

from traffic_agent.agent.sql_guard import SqlSafetyError, validate_readonly_sql


def test_select_simple_autorise_et_borne() -> None:
    sql = validate_readonly_sql("SELECT camera_id, COUNT(*) FROM jobs GROUP BY camera_id;")
    assert sql.endswith("LIMIT 100")
    assert ";" not in sql


def test_select_avec_limit_respecte_plafond() -> None:
    assert validate_readonly_sql("SELECT id FROM crossing_events LIMIT 10") == (
        "SELECT id FROM crossing_events LIMIT 10"
    )
    with pytest.raises(SqlSafetyError, match="LIMIT"):
        validate_readonly_sql("SELECT id FROM crossing_events LIMIT 500", max_limit=100)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "DELETE FROM jobs",
        "UPDATE jobs SET status = 'done'",
        "INSERT INTO jobs VALUES ('a')",
        "DROP TABLE crossing_events",
        "SELECT * FROM jobs; DROP TABLE jobs",
        "SELECT * FROM pg_shadow",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM users_secrets",
        "SELECT pg_sleep(10) FROM jobs",
        "SELECT /* ok */ * FROM jobs; -- comment\nDELETE FROM jobs",
    ],
)
def test_requetes_dangereuses_refusees(sql: str) -> None:
    with pytest.raises(SqlSafetyError):
        validate_readonly_sql(sql)
