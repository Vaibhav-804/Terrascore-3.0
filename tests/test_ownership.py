"""Ownership and verification rules, checked with raw SQL so only the database is under test."""

import pytest
from psycopg import errors

from terrascore import db
from terrascore.schemas import Answer, Fact, NdReason

FK = errors.ForeignKeyViolation
RAISE = errors.RaiseException


def company(conn, client, ric="R1"):
    return db.get_or_create_company(conn, client, "Co", ric, "GB")


def run(conn, client, company_id):
    return db.create_run(conn, client, company_id, {"m": "x"}, "v")


def source(conn, client, company_id, origin="o"):
    return db.insert_source(conn, client, company_id, origin, "ab" * 32, "p", "pdf")


def fact(conn, client, run_id, source_id, verified=True):
    f = Fact(
        client_id=client,
        run_id=run_id,
        source_id=source_id,
        name="n",
        payload={},
        location="p1",
        excerpt="x",
        verified=verified,
        reject_reason=None if verified else "r",
    )
    return db.insert_fact(conn, f)


def answer(conn, client, run_id, key="k", value="ND"):
    reason = "'not_found'" if value == "ND" else "NULL"
    return conn.execute(
        "INSERT INTO answers (client_id, run_id, column_key, value, rule_trace, nd_reason) "
        f"VALUES (%s, %s, %s, %s, 't', {reason}) RETURNING id",
        (client, run_id, key, value),
    ).fetchone()["id"]


def link(conn, client, answer_id, fact_id):
    conn.execute(
        "INSERT INTO answer_facts (client_id, answer_id, fact_id) VALUES (%s, %s, %s)",
        (client, answer_id, fact_id),
    )


@pytest.fixture
def w(conn):
    """Two clients, each with a company, run and source; plus a second company for client a."""
    c = {"conn": conn}
    c["ca"] = company(conn, "a")
    c["cb"] = company(conn, "b", "R3")
    c["ca2"] = company(conn, "a", "R2")
    c["ra"] = run(conn, "a", c["ca"])
    c["ra2"] = run(conn, "a", c["ca"])
    c["rb"] = run(conn, "b", c["cb"])
    c["sa"] = source(conn, "a", c["ca"])
    c["sa_other_co"] = source(conn, "a", c["ca2"], "o2")
    c["sb"] = source(conn, "b", c["cb"])
    return c


# --- inserts
def test_run_must_match_its_companys_client(w):
    with pytest.raises(FK):
        run(w["conn"], "b", w["ca"])


def test_source_must_match_its_companys_client(w):
    with pytest.raises(FK):
        source(w["conn"], "b", w["ca"], "new")


def test_fact_source_must_come_from_its_runs_company(w):
    with pytest.raises(RAISE):
        fact(w["conn"], "a", w["ra"], w["sa_other_co"])


def test_fact_must_match_its_run_and_source_client(w):
    # The company trigger may fire before the foreign keys; either way the row is refused.
    with pytest.raises((FK, RAISE)):
        fact(w["conn"], "b", w["ra"], w["sb"])
    with pytest.raises((FK, RAISE)):
        fact(w["conn"], "a", w["ra"], w["sb"])
    # Same company, wrong client only: the foreign key alone must refuse it.
    with pytest.raises(FK):
        fact(w["conn"], "b", w["ra"], w["sa"])


def test_answer_flag_and_link_must_match_their_runs_client(w):
    conn = w["conn"]
    with pytest.raises(FK):
        answer(conn, "b", w["ra"])
    a = answer(conn, "a", w["ra"])
    with pytest.raises(FK):
        conn.execute("INSERT INTO flags (client_id, answer_id, reason) VALUES ('b', %s, 'r')", (a,))
    f = fact(conn, "a", w["ra"], w["sa"])
    with pytest.raises(FK):
        link(conn, "b", a, f)


def test_linked_facts_must_come_from_the_same_run(w):
    conn = w["conn"]
    a = answer(conn, "a", w["ra"])
    other_run_fact = fact(conn, "a", w["ra2"], w["sa"])
    with pytest.raises(RAISE, match="different runs"):
        link(conn, "a", a, other_run_fact)


# --- parent updates
def test_parent_client_cannot_change_under_its_children(w):
    conn = w["conn"]
    answer(conn, "a", w["ra"])
    with pytest.raises(FK):
        conn.execute("UPDATE companies SET client_id = 'b' WHERE id = %s", (w["ca"],))
    with pytest.raises(FK):
        conn.execute("UPDATE runs SET client_id = 'b' WHERE id = %s", (w["ra"],))
    with pytest.raises(FK):
        conn.execute("UPDATE sources SET client_id = 'b' WHERE id = %s", (w["sa"],))


def test_run_and_source_company_cannot_change_while_facts_depend_on_them(w):
    conn = w["conn"]
    fact(conn, "a", w["ra"], w["sa"])
    with pytest.raises(RAISE):
        conn.execute("UPDATE runs SET company_id = %s WHERE id = %s", (w["ca2"], w["ra"]))
    with pytest.raises(RAISE):
        conn.execute("UPDATE sources SET company_id = %s WHERE id = %s", (w["ca2"], w["sa"]))


def test_fact_cannot_be_repointed_at_another_companys_source(w):
    conn = w["conn"]
    f = fact(conn, "a", w["ra"], w["sa"])
    with pytest.raises(RAISE):
        conn.execute("UPDATE facts SET source_id = %s WHERE id = %s", (w["sa_other_co"], f))


def test_linked_answer_and_fact_cannot_move_to_another_run(w):
    conn = w["conn"]
    a = answer(conn, "a", w["ra"])
    f = fact(conn, "a", w["ra"], w["sa"])
    link(conn, "a", a, f)
    with pytest.raises(RAISE):
        conn.execute("UPDATE answers SET run_id = %s WHERE id = %s", (w["ra2"], a))
    with pytest.raises(RAISE):
        conn.execute("UPDATE facts SET run_id = %s WHERE id = %s", (w["ra2"], f))


# --- verification
def test_nd_answer_cannot_become_a_value_while_an_unverified_fact_is_linked(w):
    conn = w["conn"]
    a = answer(conn, "a", w["ra"])
    link(conn, "a", a, fact(conn, "a", w["ra"], w["sa"], verified=False))
    with pytest.raises(RAISE, match="unverified"):
        conn.execute("UPDATE answers SET value = '5', nd_reason = NULL WHERE id = %s", (a,))


def test_fact_cannot_be_unverified_while_a_non_nd_answer_links_it(w):
    conn = w["conn"]
    a = answer(conn, "a", w["ra"], value="5")
    f = fact(conn, "a", w["ra"], w["sa"])
    link(conn, "a", a, f)
    with pytest.raises(RAISE, match="non-ND"):
        conn.execute("UPDATE facts SET verified = false, reject_reason = 'r' WHERE id = %s", (f,))


def test_fact_linked_only_by_an_nd_answer_may_be_unverified(w):
    conn = w["conn"]
    a = answer(conn, "a", w["ra"])
    f = fact(conn, "a", w["ra"], w["sa"])
    link(conn, "a", a, f)
    conn.execute("UPDATE facts SET verified = false, reject_reason = 'r' WHERE id = %s", (f,))


def test_save_answers_can_turn_an_nd_with_a_rejected_fact_into_a_value(conn, fields):
    c = company(conn, "a")
    r = run(conn, "a", c)
    s = source(conn, "a", c)
    bad = fact(conn, "a", r, s, verified=False)
    good = fact(conn, "a", r, s)
    nd = Answer(
        client_id="a",
        run_id=r,
        column_key="a1_value",
        value="ND",
        rule_trace="t",
        nd_reason=NdReason.UNCERTAIN,
        flags=["f"],
        fact_ids=[bad],
    )
    db.save_answers(conn, r, [nd], fields)
    value = nd.model_copy(update={"value": "5", "nd_reason": None, "fact_ids": [good]})
    db.save_answers(conn, r, [value], fields)
    saved = db.get_answers(conn, r)[0]
    assert (saved.value, saved.fact_ids) == ("5", [good])
    # Same answer, now with no links at all.
    db.save_answers(conn, r, [value.model_copy(update={"fact_ids": []})], fields)
    assert db.get_answers(conn, r)[0].fact_ids == []
