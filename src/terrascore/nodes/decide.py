from collections.abc import Sequence

from terrascore.schemas import ND, Answer, FieldSpec, NdReason, RunState


def decide(state: RunState, fields: Sequence[FieldSpec]) -> dict:
    # Stub: no Equileap rule exists yet, so every value field is a plain not_found.
    drafts = [
        Answer(
            client_id=state["client_id"],
            run_id=state["run_id"],
            column_key=f.column_key,
            value=ND,
            rule_trace="stub:no_rule",
            nd_reason=NdReason.NOT_FOUND,
        )
        for f in fields
        if f.kind == "value"
    ]
    return {"completed": [*state["completed"], "decide"], "drafts": drafts}
