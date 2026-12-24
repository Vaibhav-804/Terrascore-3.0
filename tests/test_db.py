import shutil

import psycopg
import pytest
from conftest import MIGRATIONS

from terrascore import db
from terrascore.db import InvalidAnswers, MigrationError
from terrascore.schemas import Answer, Fact, NdReason


def mkfact(ctx, **kw):
    base = dict(
        client_id="c1",
        run_id=ctx["run"],
        source_id=ctx["source"],
        name="leave",
        payload={"weeks": 16, "pay": 100, "who": ["birth parents"]},
        location="p. 4",
        excerpt="16 weeks at full pay",
        verified=True,
    )
    return Fact(**{**base, **kw})


def mkans(ctx, key="a1_value", **kw):
    base = dict(
        client_id="c1",
        run_id=ctx["run"],
        column_key=key,
        value="ND",
        rule_trace="t",
        nd_reason="not_found",
    )
    return Answer(**{**base, **kw})


# --- migrations and tables
def test_every_table_has_client_id_not_null(conn):
    rows = conn.execute(
        """
        SELECT t.table_name, c.is_nullable FROM information_schema.tables t
        LEFT JOIN information_schema.columns c
          ON c.table_name = t.table_name AND c.table_schema = t.table_schema
         AND c.column_name = 'client_id'
        WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE'
        """
    ).fetchall()
    # schema_migrations is bookkeeping, not tenant data; the checkpointer tables come later.
    bad = [
        r["table_name"]
        for r in rows
        if r["table_name"] != "schema_migrations" and r["is_nullable"] != "NO"
    ]
    assert bad == []
    assert {r["table_name"] for r in rows} >= {
        "companies",
        "runs",
        "sources",
        "facts",
        "answers",
        "answer_facts",
        "flags",
    }


def test_migrations_apply_once_and_rerun_as_noop(conn):
    assert db.migrate(conn, MIGRATIONS) == []
    applied = conn.execute("SELECT count(*) AS n FROM schema_migrations").fetchone()["n"]
    assert applied == len(list(MIGRATIONS.glob("*.sql")))


def test_edited_applied_migration_raises(conn, tmp_path):
    shutil.copy(MIGRATIONS / "0001_init.sql", tmp_path)
    conn.execute("DROP SCHEMA public CASCADE")
    conn.execute("CREATE SCHEMA public")
    db.migrate(conn, tmp_path)
    (tmp_path / "0001_init.sql").write_text(
        "-- edited\n" + (tmp_path / "0001_init.sql").read_text()
    )
    with pytest.raises(MigrationError):
        db.migrate(conn, tmp_path)


def test_failing_migration_leaves_nothing_behind(conn, tmp_path):
    for f in MIGRATIONS.glob("*.sql"):
        shutil.copy(f, tmp_path)
    (tmp_path / "9999_bad.sql").write_text("CREATE TABLE half (id int); SELECT nope FROM nowhere;")
    with pytest.raises(psycopg.Error):
        db.migrate(conn, tmp_path)
    assert conn.execute("SELECT to_regclass('half') AS t").fetchone()["t"] is None
    names = [r["filename"] for r in conn.execute("SELECT filename FROM schema_migrations")]
    assert names == sorted(f.name for f in MIGRATIONS.glob("*.sql"))


# --- values
def test_null_value_rejected_by_database(conn, run_ctx):
    with pytest.raises(psycopg.errors.NotNullViolation):
        conn.execute(
            "INSERT INTO answers (client_id, run_id, column_key, value, rule_trace) "
            "VALUES ('c1', %s, 'k', NULL, 't')",
            (run_ctx["run"],),
        )


def test_empty_value_with_rule_trace_accepted_and_empty_trace_rejected(conn, run_ctx):
    sql = (
        "INSERT INTO answers (client_id, run_id, column_key, value, rule_trace) "
        "VALUES ('c1', %s, %s, '', %s)"
    )
    conn.execute(sql, (run_ctx["run"], "k1", "blank_on_purpose"))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(sql, (run_ctx["run"], "k2", ""))


def test_raw_sql_nd_without_reason_and_reason_on_non_nd_rejected(conn, run_ctx):
    sql = (
        "INSERT INTO answers (client_id, run_id, column_key, value, rule_trace, nd_reason) "
        "VALUES ('c1', %s, %s, %s, 't', %s)"
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(sql, (run_ctx["run"], "k1", "ND", None))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(sql, (run_ctx["run"], "k2", "5", "not_found"))


# --- facts
def test_multi_part_payload_round_trips_and_table_has_no_value_column(conn, run_ctx):
    fid = db.insert_fact(conn, mkfact(run_ctx))
    got = conn.execute("SELECT payload FROM facts WHERE id = %s", (fid,)).fetchone()["payload"]
    assert got == {"weeks": 16, "pay": 100, "who": ["birth parents"]}
    cols = {
        r["column_name"]
        for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'facts'"
        )
    }
    assert "value" not in cols


def test_rejected_fact_is_stored_with_its_reason(conn, run_ctx):
    fid = db.insert_fact(
        conn, mkfact(run_ctx, verified=False, reject_reason="excerpt not in source")
    )
    row = conn.execute("SELECT verified, reject_reason FROM facts WHERE id = %s", (fid,)).fetchone()
    assert row == {"verified": False, "reject_reason": "excerpt not in source"}


def test_unverified_fact_without_reason_rejected_by_database(conn, run_ctx):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO facts (client_id, run_id, source_id, name, payload, location, excerpt,"
            " verified)"
            " VALUES ('c1', %s, %s, 'n', '{}', 'p', 'x', false)",
            (run_ctx["run"], run_ctx["source"]),
        )


def test_non_nd_answer_linking_unverified_fact_rejected(conn, run_ctx, fields):
    fid = db.insert_fact(conn, mkfact(run_ctx, verified=False, reject_reason="r"))
    a = mkans(run_ctx, value="5", nd_reason=None, fact_ids=[fid])
    with pytest.raises(InvalidAnswers):
        db.save_answers(conn, run_ctx["run"], [a], fields)
    # And the trigger holds even when save_answers is bypassed.
    aid = conn.execute(
        "INSERT INTO answers (client_id, run_id, column_key, value, rule_trace) "
        "VALUES ('c1', %s, 'a1_value', '5', 't') RETURNING id",
        (run_ctx["run"],),
    ).fetchone()["id"]
    with pytest.raises(psycopg.Error, match="unverified"):
        conn.execute(
            "INSERT INTO answer_facts (client_id, answer_id, fact_id) VALUES ('c1', %s, %s)",
            (aid, fid),
        )


def test_nd_answer_may_link_a_rejected_fact(conn, run_ctx, fields):
    fid = db.insert_fact(conn, mkfact(run_ctx, verified=False, reject_reason="r"))
    db.save_answers(conn, run_ctx["run"], [mkans(run_ctx, fact_ids=[fid])], fields)
    assert db.get_answers(conn, run_ctx["run"])[0].fact_ids == [fid]


# --- save
def test_answer_for_non_value_field_rejected(conn, run_ctx, fields):
    with pytest.raises(InvalidAnswers):
        db.save_answers(conn, run_ctx["run"], [mkans(run_ctx, key="a1_comment")], fields)


def test_flag_changes_reach_the_database(conn, run_ctx, fields):
    a = mkans(run_ctx)
    db.save_answers(conn, run_ctx["run"], [a], fields)
    changed = a.model_copy(update={"nd_reason": NdReason.KEYWORD_HIT, "flags": ["keyword on p. 7"]})
    db.save_answers(conn, run_ctx["run"], [changed], fields)
    got = db.get_answers(conn, run_ctx["run"])[0]
    assert (got.nd_reason.value, got.flags) == ("keyword_hit", ["keyword on p. 7"])


def test_one_invalid_draft_means_nothing_is_written(conn, run_ctx, fields):
    good = mkans(run_ctx, key="a1_value")
    bad = mkans(run_ctx, key="not_a_field")
    with pytest.raises(InvalidAnswers):
        db.save_answers(conn, run_ctx["run"], [good, bad], fields)
    assert db.get_answers(conn, run_ctx["run"]) == []


def test_rerunning_save_keeps_ids_and_adds_no_duplicates(conn, run_ctx, fields):
    fid = db.insert_fact(conn, mkfact(run_ctx))
    drafts = [
        mkans(run_ctx, key="a1_value", value="5", nd_reason=None, fact_ids=[fid]),
        mkans(run_ctx, key="b1_first", nd_reason="uncertain", flags=["f"]),
    ]
    db.save_answers(conn, run_ctx["run"], drafts, fields)
    first = db.get_answers(conn, run_ctx["run"])
    db.save_answers(conn, run_ctx["run"], drafts, fields)
    assert db.get_answers(conn, run_ctx["run"]) == first
    assert conn.execute("SELECT count(*) AS n FROM flags").fetchone()["n"] == 1
    assert conn.execute("SELECT count(*) AS n FROM answer_facts").fetchone()["n"] == 1


# --- companies and runs
def test_same_ric_reuses_row_and_other_client_is_separate(conn):
    a = db.get_or_create_company(conn, "c1", "Acme", "ACME.X", "GB")
    assert db.get_or_create_company(conn, "c1", "Acme", "ACME.X", "GB") == a
    assert db.get_or_create_company(conn, "c2", "Acme", "ACME.X", "GB") != a


def test_second_run_of_a_company_is_a_new_run_on_the_same_company(conn):
    c = db.get_or_create_company(conn, "c1", "Acme", "ACME.X", "GB")
    r1 = db.create_run(conn, "c1", c, {"locate": "a"}, "v")
    r2 = db.create_run(conn, "c1", c, {"locate": "a"}, "v")
    assert r1 != r2
    assert conn.execute("SELECT count(*) AS n FROM companies").fetchone()["n"] == 1


def flag_rows(conn):
    return conn.execute("SELECT id, answer_id, reason FROM flags ORDER BY id").fetchall()


def test_rerunning_save_keeps_flag_ids(conn, run_ctx, fields):
    drafts = [mkans(run_ctx, nd_reason="uncertain", flags=["one", "two"])]
    db.save_answers(conn, run_ctx["run"], drafts, fields)
    before = flag_rows(conn)
    db.save_answers(conn, run_ctx["run"], drafts, fields)
    assert flag_rows(conn) == before


def test_changing_flags_keeps_the_ids_of_the_ones_that_stay(conn, run_ctx, fields):
    first = mkans(run_ctx, nd_reason="uncertain", flags=["keep", "drop"])
    db.save_answers(conn, run_ctx["run"], [first], fields)
    ids = {r["reason"]: r["id"] for r in flag_rows(conn)}
    db.save_answers(
        conn, run_ctx["run"], [first.model_copy(update={"flags": ["keep", "new"]})], fields
    )
    after = {r["reason"]: r["id"] for r in flag_rows(conn)}
    assert after["keep"] == ids["keep"]
    assert set(after) == {"keep", "new"}


def test_a_database_error_on_a_later_answer_changes_nothing(conn, run_ctx, fields):
    fid = db.insert_fact(conn, mkfact(run_ctx))
    existing = mkans(run_ctx, key="a1_value", nd_reason="uncertain", flags=["old"])
    db.save_answers(conn, run_ctx["run"], [existing], fields)
    before = (db.get_answers(conn, run_ctx["run"]), flag_rows(conn))
    conn.execute(
        """
        CREATE FUNCTION boom() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'forced failure'; END;
        $$ LANGUAGE plpgsql
        """
    )
    conn.execute(
        "CREATE TRIGGER boom BEFORE INSERT ON answers FOR EACH ROW "
        "WHEN (NEW.column_key = 'b1_first') EXECUTE FUNCTION boom()"
    )
    drafts = [
        mkans(run_ctx, key="a1_value", value="5", nd_reason=None, fact_ids=[fid], comment="new"),
        mkans(run_ctx, key="b1_first"),
    ]
    with pytest.raises(psycopg.errors.RaiseException, match="forced failure"):
        db.save_answers(conn, run_ctx["run"], drafts, fields)
    assert (db.get_answers(conn, run_ctx["run"]), flag_rows(conn)) == before
    assert conn.execute("SELECT count(*) AS n FROM answer_facts").fetchone()["n"] == 0


def test_insert_source_for_a_row_owned_by_another_client_raises_and_keeps_the_path(conn):
    company = db.get_or_create_company(conn, "a", "Acme", "ACME.X", "GB")
    sid = db.insert_source(conn, "a", company, "http://x/r.pdf", "cd" * 32, "orig/path", "pdf")
    with pytest.raises(db.SourceOwnerMismatch):
        db.insert_source(conn, "b", company, "http://x/r.pdf", "cd" * 32, "other/path", "pdf")
    row = conn.execute(
        "SELECT client_id, stored_path FROM sources WHERE id = %s", (sid,)
    ).fetchone()
    assert row == {"client_id": "a", "stored_path": "orig/path"}


def test_insert_source_again_for_the_same_client_updates_the_path_and_returns_the_row(conn):
    company = db.get_or_create_company(conn, "a", "Acme", "ACME.X", "GB")
    first = db.insert_source(conn, "a", company, "http://x/r.pdf", "cd" * 32, "old/path", "pdf")
    again = db.insert_source(conn, "a", company, "http://x/r.pdf", "cd" * 32, "new/path", "pdf")
    assert again == first
    row = conn.execute("SELECT stored_path FROM sources WHERE id = %s", (first,)).fetchone()
    assert row["stored_path"] == "new/path"
    assert conn.execute("SELECT count(*) AS n FROM sources").fetchone()["n"] == 1
