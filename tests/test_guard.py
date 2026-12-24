import pytest
from conftest import assert_safe_test_database, reset_test_database, scratch_database
from psycopg import errors

from terrascore import db


def database_exists(conn, name):
    row = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
    return row is not None


def test_reset_refuses_a_database_not_named_test_before_dropping_anything(conn):
    # A real connection to a database that is not *_test, holding a table that must survive.
    with scratch_database(conn) as url:
        other = db.connect(url)
        try:
            other.execute("CREATE TABLE precious (id int)")
            with pytest.raises(RuntimeError, match="not a \\*_test database"):
                reset_test_database(other)
            assert other.execute("SELECT to_regclass('precious') AS t").fetchone()["t"] is not None
        finally:
            other.close()


def test_guard_accepts_the_test_database(conn):
    assert_safe_test_database(conn)


class RecordingConn:
    """Stands in for a connection and records every statement sent to it."""

    def __init__(self, database, hostaddr):
        self.database = database
        self.statements = []

        class Info:
            pass

        self.info = Info()
        self.info.hostaddr = hostaddr

    def execute(self, sql):
        self.statements.append(sql)

        class Result:
            def fetchone(inner):
                return {"d": self.database}

        return Result()


@pytest.mark.parametrize("addr", ["10.0.0.5", "93.184.216.34", "2001:db8::1", "", "not-an-ip"])
def test_guard_refuses_a_non_loopback_address_before_any_drop(addr):
    # A *_test name is not enough: PGHOSTADDR can point libpq at a remote server while
    # info.host still says localhost, so the live connection's address decides.
    fake = RecordingConn("app_test", addr)
    with pytest.raises(RuntimeError, match="loopback"):
        reset_test_database(fake)
    assert not any("DROP" in str(s) for s in fake.statements)


@pytest.mark.parametrize("addr", ["127.0.0.1", "::1"])
def test_guard_accepts_loopback_addresses(addr):
    assert_safe_test_database(RecordingConn("app_test", addr))


def test_scratch_database_has_a_unique_name_and_is_removed_afterwards(conn):
    seen = []
    for _ in range(2):
        with scratch_database(conn) as url:
            name = url.rsplit("/", 1)[1]
            assert database_exists(conn, name)
            seen.append(name)
        assert not database_exists(conn, name)
    assert seen[0] != seen[1]


def test_scratch_database_is_removed_even_when_the_body_fails(conn):
    with pytest.raises(ZeroDivisionError):
        with scratch_database(conn) as url:
            name = url.rsplit("/", 1)[1]
            raise ZeroDivisionError
    assert not database_exists(conn, name)


def test_scratch_database_never_drops_one_it_did_not_create(conn):
    # Run the helper against a name that is taken: it must fail and leave that database alone.
    with scratch_database(conn) as url:
        victim = url.rsplit("/", 1)[1]
        other = db.connect(url)
        try:
            other.execute("CREATE TABLE precious (id int)")
            with pytest.raises(errors.DuplicateDatabase):
                with scratch_database(conn, name=victim):
                    pytest.fail("the body must not run")
            assert other.execute("SELECT to_regclass('precious') AS t").fetchone()["t"]
        finally:
            other.close()
        assert database_exists(conn, victim)
