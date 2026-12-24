from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml

from terrascore.schemas import Answer, Fact, FieldSpec


class MissingAnswer(Exception):
    pass


def load_fields(path: Path) -> list[FieldSpec]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [FieldSpec.model_validate(f) for f in data["fields"]]


def answers_to_row(
    fields: Sequence[FieldSpec],
    answers: Sequence[Answer],
    facts_by_answer: Mapping[int, Sequence[Fact]],
) -> dict[str, str]:
    """One template row in config order. 06 owns the real evidence and comment format."""
    by_key = {a.column_key: a for a in answers}
    value_keys = [f.column_key for f in fields if f.kind == "value"]
    unknown = set(by_key) - set(value_keys)
    if unknown:
        raise MissingAnswer(f"answers for non-value fields: {sorted(unknown)}")
    missing = [k for k in value_keys if k not in by_key]
    if missing:
        raise MissingAnswer(f"no answer for value fields: {missing}")

    cells: dict[str, dict[str, str]] = {}
    for block in dict.fromkeys(f.block for f in fields):
        block_answers = [
            by_key[f.column_key] for f in fields if f.block == block and f.kind == "value"
        ]
        facts = [x for a in block_answers for x in facts_by_answer.get(a.id, [])]
        cells[block] = {
            "evidence": "; ".join(dict.fromkeys(f"{x.source_id}: {x.location}" for x in facts)),
            "excerpt": "; ".join(dict.fromkeys(x.excerpt for x in facts)),
            "comment": "; ".join(a.comment for a in block_answers if a.comment),
        }

    return {
        f.column_key: by_key[f.column_key].value if f.kind == "value" else cells[f.block][f.kind]
        for f in fields
    }
