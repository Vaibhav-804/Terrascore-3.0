import argparse
import hashlib
import json
from pathlib import Path

import psycopg

from terrascore import db
from terrascore.config import Settings, get_settings
from terrascore.export.rows import answers_to_row, load_fields
from terrascore.graph import build_graph, close_graph
from terrascore.llm import FakeModel

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def run_company(
    settings: Settings,
    conn: psycopg.Connection,
    *,
    client_id: str,
    company: str,
    ric: str,
    country: str,
    fields_path: Path,
) -> dict[str, str]:
    fields = load_fields(fields_path)
    company_id = db.get_or_create_company(conn, client_id, company, ric, country)
    run_id = db.create_run(
        conn,
        client_id,
        company_id,
        {"locate": settings.gemini_model, "extract": settings.anthropic_model},
        hashlib.sha256(Path(fields_path).read_bytes()).hexdigest(),
    )
    graph = None
    try:
        db.set_run_status(conn, run_id, "running")
        graph = build_graph(settings, conn, FakeModel({}), fields)
        graph.invoke(
            {
                "client_id": client_id,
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
        if graph is not None:
            close_graph(graph)
    db.set_run_status(conn, run_id, "succeeded")
    return answers_to_row(
        fields, db.get_answers(conn, run_id), db.get_facts_for_answers(conn, run_id)
    )


def _run(args: argparse.Namespace) -> None:
    settings = get_settings()
    conn = db.connect(settings.database_url)
    try:
        db.migrate(conn, MIGRATIONS)
        row = run_company(
            settings,
            conn,
            client_id=args.client_id,
            company=args.company,
            ric=args.ric,
            country=args.country,
            fields_path=args.fields,
        )
    finally:
        conn.close()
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
