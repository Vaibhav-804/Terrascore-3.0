import pytest
from conftest import assert_safe_test_database, reset_test_database

from terrascore import db


def test_reset_refuses_a_database_not_named_test_before_dropping_anything(settings, conn):
    # A real connection to a database called *_guard, holding a table that must survive.
    conn.execute("DROP DATABASE IF EXISTS terrascore_guard")
    conn.execute("CREATE DATABASE terrascore_guard")
    guard_url = settings.database_url.rsplit("/", 1)[0] + "/terrascore_guard"
    other = db.connect(guard_url)
    try:
        other.execute("CREATE TABLE precious (id int)")
        with pytest.raises(RuntimeError, match="not a \\*_test database"):
            reset_test_database(other)
        assert other.execute("SELECT to_regclass('precious') AS t").fetchone()["t"] is not None
    finally:
        other.close()
        conn.execute("DROP DATABASE terrascore_guard")


def test_guard_accepts_the_test_database(conn):
    assert_safe_test_database(conn)


def test_guard_checks_the_real_connection_not_the_url(conn, monkeypatch):
    class Info:
        host = "db.example.com"

    class Fake:
        info = Info()

        def execute(self, sql):
            return conn.execute(sql)

    with pytest.raises(RuntimeError, match="db.example.com"):
        assert_safe_test_database(Fake())
