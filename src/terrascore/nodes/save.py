from collections.abc import Sequence

import psycopg

from terrascore.db import save_answers
from terrascore.schemas import FieldSpec, RunState


def save(state: RunState, conn: psycopg.Connection, fields: Sequence[FieldSpec]) -> dict:
    save_answers(conn, state["run_id"], state["drafts"], fields)
    return {"completed": [*state["completed"], "save"]}
