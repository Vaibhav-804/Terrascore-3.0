import pytest

from terrascore.export.rows import MissingAnswer, answers_to_row
from terrascore.schemas import Answer, Fact


def ans(key, id, comment="", **kw):
    return Answer(
        id=id,
        client_id="c",
        run_id=1,
        column_key=key,
        value=kw.pop("value", "ND"),
        rule_trace="t",
        comment=comment,
        nd_reason=kw.pop("nd_reason", "not_found"),
        **kw,
    )


def fact(id, loc, ex, src=1):
    return Fact(
        id=id,
        client_id="c",
        run_id=1,
        source_id=src,
        name="n",
        payload={},
        location=loc,
        excerpt=ex,
        verified=True,
    )


def test_block_cells_are_shared_by_every_value_field_in_the_block(fields):
    answers = [
        ans("a1_value", 1, "one"),
        ans("b1_first", 2, "two", value="5", nd_reason=None),
        ans("b1_second", 3, "three"),
    ]
    facts = {2: [fact(10, "p. 4", "text A")], 3: [fact(11, "p. 9", "text B", src=2)]}
    row = answers_to_row(fields, answers, facts)
    assert list(row) == [f.column_key for f in fields]
    assert row["a1_value"] == "ND" and row["b1_first"] == "5"
    assert row["b1_evidence"] == "1: p. 4; 2: p. 9"
    assert row["b1_excerpt"] == "text A; text B"
    assert row["b1_comment"] == "two; three"
    assert row["a1_comment"] == "one" and row["a1_evidence"] == ""


def test_row_builder_raises_when_a_value_field_has_no_answer(fields):
    with pytest.raises(MissingAnswer):
        answers_to_row(fields, [ans("a1_value", 1)], {})


def test_row_builder_rejects_answers_for_non_value_fields(fields):
    every = [ans(k, i) for i, k in enumerate(["a1_value", "b1_first", "b1_second"])]
    with pytest.raises(MissingAnswer):
        answers_to_row(fields, [*every, ans("a1_comment", 9)], {})


def test_evidence_and_excerpt_entries_line_up_one_to_one(fields):
    answers = [ans("a1_value", 1), ans("b1_first", 2), ans("b1_second", 3)]
    facts = {
        2: [fact(10, "p. 4", "first"), fact(11, "p. 4", "second")],
        3: [fact(12, "p. 9", "first")],
    }
    row = answers_to_row(fields, answers, facts)
    evidence = row["b1_evidence"].split("; ")
    excerpts = row["b1_excerpt"].split("; ")
    assert list(zip(evidence, excerpts, strict=True)) == [
        ("1: p. 4", "first"),
        ("1: p. 4", "second"),
        ("1: p. 9", "first"),
    ]


def test_only_a_fact_matching_in_source_location_and_excerpt_is_dropped(fields):
    answers = [ans("a1_value", 1), ans("b1_first", 2), ans("b1_second", 3)]
    twin = fact(10, "p. 4", "same")
    facts = {
        2: [twin, fact(11, "p. 4", "same", src=2)],
        3: [fact(12, "p. 4", "same"), fact(13, "p. 5", "same")],
    }
    row = answers_to_row(fields, answers, facts)
    assert row["b1_evidence"] == "1: p. 4; 2: p. 4; 1: p. 5"
    assert row["b1_excerpt"] == "same; same; same"
