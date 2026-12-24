import argparse
import hashlib
import json
from pathlib import Path

from terrascore import db
from terrascore.config import get_settings
from terrascore.export.rows import answers_to_row, load_fields
from terrascore.graph import build_graph, close_graph
from terrascore.llm import FakeModel

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def _run(args: argparse.Namespace) -> None:
    settings = get_settings()
    fields = load_fields(args.fields)
    conn = db.connect(settings.database_url)
    db.migrate(conn, MIGRATIONS)
    company_id = db.get_or_create_company(
        conn, args.client_id, args.company, args.ric, args.country
    )
    run_id = db.create_run(
        conn,
        args.client_id,
        company_id,
        {"locate": settings.gemini_model, "extract": settings.anthropic_model},
        hashlib.sha256(Path(args.fields).read_bytes()).hexdigest(),
    )
    db.set_run_status(conn, run_id, "running")
    graph = build_graph(settings, conn, FakeModel({}), fields)
    try:
        graph.invoke(
            {
                "client_id": args.client_id,
                "run_id": run_id,
                "company_id": company_id,
                "completed": [],
                "drafts": [],
            },
            {"configurable": {"thread_id": str(run_id)}},
        )
    except Exception:
        db.set_run_status(conn, run_id, "failed")
        raise
    finally:
        close_graph(graph)
    db.set_run_status(conn, run_id, "succeeded")
    row = answers_to_row(
        fields, db.get_answers(conn, run_id), db.get_facts_for_answers(conn, run_id)
    )
    print(json.dumps(row, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="terrascore")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run one company with the fake model")
    run.add_argument("--company", required=True)
    run.add_argument("--ric", required=True)
    run.add_argument("--country", required=True)
    run.add_argument("--fields", required=True, type=Path)
    run.add_argument("--client-id", default="default")
    run.set_defaults(func=_run)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
