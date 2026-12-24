import argparse
from types import SimpleNamespace

import psycopg
import pytest
from conftest import FIELDS_PATH

from terrascore import __main__ as cli
from terrascore import db, graph


def statuses(conn):
    return [r["status"] for r in conn.execute("SELECT status FROM runs ORDER BY id")]


def args():
    return argparse.Namespace(
        company="Fake Co", ric="FAKE.X", country="GB", fields=FIELDS_PATH, client_id="c1"
    )


def test_run_is_marked_failed_when_build_graph_fails(settings, conn, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no graph")

    monkeypatch.setattr(cli, "build_graph", broken)
    with pytest.raises(RuntimeError, match="no graph"):
        cli.run_company(
            settings,
            conn,
            client_id="c1",
            company="Fake Co",
            ric="FAKE.X",
            country="GB",
            fields_path=FIELDS_PATH,
        )
    assert statuses(conn) == ["failed"]


def test_run_is_marked_failed_and_connection_closed_when_the_checkpointer_fails(
    settings, conn, monkeypatch
):
    opened = []
    real_connect = psycopg.connect

    def tracking_connect(*a, **k):
        c = real_connect(*a, **k)
        opened.append(c)
        return c

    class BrokenSaver:
        def __init__(self, c):
            pass

        def setup(self):
            raise RuntimeError("checkpointer down")

    monkeypatch.setattr(graph, "psycopg", SimpleNamespace(connect=tracking_connect))
    monkeypatch.setattr(graph, "PostgresSaver", BrokenSaver)
    with pytest.raises(RuntimeError, match="checkpointer down"):
        cli.run_company(
            settings,
            conn,
            client_id="c1",
            company="Fake Co",
            ric="FAKE.X",
            country="GB",
            fields_path=FIELDS_PATH,
        )
    assert statuses(conn) == ["failed"]
    assert len(opened) == 1 and opened[0].closed


def test_cli_closes_the_connection_it_opened_even_when_the_run_fails(settings, conn, monkeypatch):
    opened = []
    real_connect = db.connect

    def tracking_connect(url):
        c = real_connect(url)
        opened.append(c)
        return c

    def broken(*a, **k):
        raise RuntimeError("no graph")

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "connect", tracking_connect)
    monkeypatch.setattr(cli, "build_graph", broken)
    with pytest.raises(RuntimeError):
        cli._run(args())
    assert len(opened) == 1 and opened[0].closed
    assert statuses(conn) == ["failed"]


def test_a_good_run_ends_succeeded(settings, conn):
    row = cli.run_company(
        settings,
        conn,
        client_id="c1",
        company="Fake Co",
        ric="FAKE.X",
        country="GB",
        fields_path=FIELDS_PATH,
    )
    assert statuses(conn) == ["succeeded"] and row["a1_value"] == "ND"
