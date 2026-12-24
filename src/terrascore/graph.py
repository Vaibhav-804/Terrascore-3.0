from collections.abc import Sequence
from functools import partial

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row

from terrascore.config import Settings
from terrascore.llm import ModelClient
from terrascore.nodes import acquire, decide, extract, flag, locate, parse, save, verify
from terrascore.schemas import FieldSpec, RunState


def build_graph(
    settings: Settings,
    conn: psycopg.Connection,
    model: ModelClient,
    fields: Sequence[FieldSpec],
):
    """Wire the fixed flow. `model` is unused until the real locate and extract steps."""
    g = StateGraph(RunState)
    steps = [
        ("acquire", acquire.acquire),
        ("parse", parse.parse),
        ("locate", locate.locate),
        ("extract", extract.extract),
        ("verify", verify.verify),
        ("decide", partial(decide.decide, fields=fields)),
        ("flag", flag.flag),
        ("save", partial(save.save, conn=conn, fields=fields)),
    ]
    for name, fn in steps:
        g.add_node(name, fn)
    g.add_edge(START, steps[0][0])
    for (a, _), (b, _) in zip(steps, steps[1:], strict=False):
        g.add_edge(a, b)
    g.add_edge(steps[-1][0], END)

    # The checkpointer gets its own connection, so graph state commits independently.
    saver_conn = psycopg.connect(
        settings.database_url, autocommit=True, prepare_threshold=0, row_factory=dict_row
    )
    try:
        saver = PostgresSaver(saver_conn)
        saver.setup()
        return g.compile(checkpointer=saver)
    except Exception:
        saver_conn.close()
        raise


def close_graph(graph) -> None:
    graph.checkpointer.conn.close()
