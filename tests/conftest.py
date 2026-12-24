import socket
from pathlib import Path

import psycopg
import pytest

from terrascore import db
from terrascore.config import LOCAL_HOSTS, Settings, get_test_settings
from terrascore.export.rows import load_fields

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
FIELDS_PATH = Path(__file__).parent / "fixtures" / "fields.yaml"
_LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0"}


@pytest.fixture(autouse=True)
def block_outbound_network(monkeypatch):
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def check(address):
        if isinstance(address, tuple) and address[0] not in _LOCAL:
            raise RuntimeError(f"outbound connection blocked in tests: {address!r}")

    def connect(self, address):
        check(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        check(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


def assert_safe_test_database(conn: psycopg.Connection) -> None:
    """Refuse to touch a connection that is not a local database named *_test."""
    name = conn.execute("SELECT current_database() AS d").fetchone()["d"]
    if not name.endswith("_test"):
        raise RuntimeError(f"refusing to reset {name!r}: not a *_test database")
    host = conn.info.host
    if host not in LOCAL_HOSTS and not host.startswith("/"):
        raise RuntimeError(f"refusing to reset a database on {host!r}")


def reset_test_database(conn: psycopg.Connection) -> None:
    assert_safe_test_database(conn)
    conn.execute("DROP SCHEMA public CASCADE")
    conn.execute("CREATE SCHEMA public")
    db.migrate(conn, MIGRATIONS)


@pytest.fixture(scope="session")
def settings(tmp_path_factory) -> Settings:
    from dataclasses import replace

    s = get_test_settings(env_file=ROOT / ".env")
    return replace(s, storage_dir=tmp_path_factory.mktemp("sources"))


@pytest.fixture
def fields():
    return load_fields(FIELDS_PATH)


@pytest.fixture
def conn(settings):
    """A migrated, empty test database."""
    c = db.connect(settings.database_url)
    reset_test_database(c)
    yield c
    c.close()


@pytest.fixture
def run_ctx(conn):
    """company, run and source ids for tests that need rows to hang answers on."""
    company = db.get_or_create_company(conn, "c1", "Acme", "ACME.X", "GB")
    run = db.create_run(conn, "c1", company, {"locate": "m1", "extract": "m2"}, "v0")
    source = db.insert_source(conn, "c1", company, "http://x/report.pdf", "ab" * 32, "p", "pdf")
    return {"company": company, "run": run, "source": source}


def raw_conn(settings) -> psycopg.Connection:
    return db.connect(settings.database_url)
