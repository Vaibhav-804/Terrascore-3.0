import contextlib
import ipaddress
import socket
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from terrascore import db
from terrascore.config import Settings, get_test_settings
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
    """Refuse a connection that is not a *_test database on a loopback address.

    Asks the live connection, not the URL: PGHOSTADDR can point libpq at another server while
    `info.host` still says localhost.
    """
    name = conn.execute("SELECT current_database() AS d").fetchone()["d"]
    if not name.endswith("_test"):
        raise RuntimeError(f"refusing to reset {name!r}: not a *_test database")
    addr = conn.info.hostaddr
    try:
        loopback = ipaddress.ip_address(addr).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise RuntimeError(f"refusing to reset a database at {addr!r}: not a loopback address")


@contextlib.contextmanager
def scratch_database(conn: psycopg.Connection, name: str | None = None):
    """Create a uniquely named database, yield its URL, and drop only what this call created."""
    assert_safe_test_database(conn)
    name = name or f"terrascore_scratch_{uuid.uuid4().hex[:12]}"
    ident = sql.Identifier(name)
    # If this fails the database was not ours, so nothing below runs and nothing is dropped.
    conn.execute(sql.SQL("CREATE DATABASE {}").format(ident))
    try:
        yield _url_for(conn, name)
    finally:
        conn.execute(sql.SQL("DROP DATABASE {}").format(ident))


def _url_for(conn: psycopg.Connection, name: str) -> str:
    i = conn.info
    host = f"[{i.host}]" if ":" in i.host else i.host
    return f"postgresql://{i.user}:{i.password}@{host}:{i.port}/{name}"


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
