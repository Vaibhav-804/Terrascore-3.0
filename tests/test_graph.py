from terrascore import db
from terrascore.export.rows import answers_to_row
from terrascore.graph import build_graph, close_graph
from terrascore.llm import FakeModel
from terrascore.schemas import Answer, NdReason, RunState

ORDER = ["acquire", "parse", "locate", "extract", "verify", "decide", "flag", "save"]


def run_graph(settings, conn, fields):
    c = db.get_or_create_company(conn, "c1", "Fake Co", "FAKE.X", "GB")
    run = db.create_run(
        conn, "c1", c, {"locate": settings.gemini_model, "extract": settings.anthropic_model}, "v0"
    )
    graph = build_graph(settings, conn, FakeModel({}), fields)
    cfg = {"configurable": {"thread_id": str(run)}}
    try:
        final = graph.invoke(
            {"client_id": "c1", "run_id": run, "company_id": c, "completed": [], "drafts": []}, cfg
        )
        snapshot = graph.get_state(cfg)
    finally:
        close_graph(graph)
    return run, final, snapshot


def test_nodes_run_in_the_fixed_order(settings, conn, fields):
    _, final, _ = run_graph(settings, conn, fields)
    assert final["completed"] == ORDER


def test_state_holds_only_ids_and_small_values(settings, conn, fields):
    _, final, _ = run_graph(settings, conn, fields)
    assert set(final) == set(RunState.__annotations__)
    assert all(isinstance(a, Answer) for a in final["drafts"])
    assert all(len(a.model_dump_json()) < 1000 for a in final["drafts"])


def test_a_checkpoint_exists_after_the_run(settings, conn, fields):
    run, _, snapshot = run_graph(settings, conn, fields)
    assert snapshot.config["configurable"]["thread_id"] == str(run)
    assert snapshot.values["completed"] == ORDER


def test_one_fake_company_yields_a_template_shaped_row(settings, conn, fields):
    run, _, _ = run_graph(settings, conn, fields)
    row = answers_to_row(fields, db.get_answers(conn, run), db.get_facts_for_answers(conn, run))
    assert list(row) == [f.column_key for f in fields]
    assert row["a1_value"] == "ND" and row["b1_evidence"] == ""


def test_flag_step_changes_reach_the_database(settings, conn, fields, monkeypatch):
    def flag(state):
        drafts = [
            d.model_copy(update={"nd_reason": NdReason.KEYWORD_HIT, "flags": ["kw p. 3"]})
            for d in state["drafts"]
        ]
        return {"completed": [*state["completed"], "flag"], "drafts": drafts}

    monkeypatch.setattr("terrascore.nodes.flag.flag", flag)
    run, _, _ = run_graph(settings, conn, fields)
    saved = db.get_answers(conn, run)
    assert saved and all(
        a.nd_reason == NdReason.KEYWORD_HIT and a.flags == ["kw p. 3"] for a in saved
    )


def test_outbound_non_local_connections_are_blocked():
    import socket

    import pytest

    s = socket.socket()
    try:
        with pytest.raises(RuntimeError, match="blocked"):
            s.connect(("93.184.216.34", 80))
        with pytest.raises(RuntimeError, match="blocked"):
            s.connect_ex(("93.184.216.34", 80))
    finally:
        s.close()
