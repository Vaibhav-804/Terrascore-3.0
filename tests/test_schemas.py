import pytest
from pydantic import ValidationError

from terrascore.schemas import Answer, Fact, FieldSpec, NdReason


def ans(**kw):
    base = dict(client_id="c", run_id=1, column_key="k", value="ND", rule_trace="r")
    return Answer(**{**base, **kw})


def test_nd_without_reason_rejected():
    with pytest.raises(ValidationError):
        ans()


def test_non_nd_with_reason_rejected():
    with pytest.raises(ValidationError):
        ans(value="5", nd_reason=NdReason.NOT_FOUND)


@pytest.mark.parametrize("reason", ["keyword_hit", "uncertain", "source_not_checked"])
def test_flaggable_nd_reasons_need_a_flag(reason):
    with pytest.raises(ValidationError):
        ans(nd_reason=reason)
    assert ans(nd_reason=reason, flags=["check"]).flags == ["check"]


def test_not_found_without_flag_accepted():
    assert ans(nd_reason="not_found").flags == []


def test_unknown_field_kind_rejected():
    with pytest.raises(ValidationError):
        FieldSpec(column_key="k", label="l", block="b", kind="formula")


def test_empty_value_needs_rule_trace():
    assert ans(value="", rule_trace="blank_on_purpose").value == ""
    with pytest.raises(ValidationError):
        ans(value="", rule_trace="")


def test_none_value_rejected():
    with pytest.raises(ValidationError):
        ans(value=None)


def fact(**kw):
    base = dict(
        client_id="c",
        run_id=1,
        source_id=1,
        name="n",
        payload={},
        location="p1",
        excerpt="x",
        verified=True,
    )
    return Fact(**{**base, **kw})


def test_unverified_fact_needs_reason_and_verified_must_not_have_one():
    with pytest.raises(ValidationError):
        fact(verified=False)
    with pytest.raises(ValidationError):
        fact(reject_reason="why")
    assert fact(verified=False, reject_reason="excerpt not in source").verified is False


def test_fact_needs_location_and_excerpt():
    with pytest.raises(ValidationError):
        fact(location="")
    with pytest.raises(ValidationError):
        fact(excerpt="")
