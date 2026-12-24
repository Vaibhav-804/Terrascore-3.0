import hashlib
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from terrascore.schemas import ND, Answer, Fact, FieldSpec


class MigrationError(Exception):
    pass


class InvalidAnswers(Exception):
    pass


class SourceOwnerMismatch(Exception):
    pass


def connect(url: str) -> psycopg.Connection:
    # Autocommit so that each `with conn.transaction()` is a real transaction.
    return psycopg.connect(url, autocommit=True, row_factory=dict_row)


def migrate(conn: psycopg.Connection, directory: Path) -> list[str]:
    """Apply new .sql files in name order, one transaction each. Returns the files applied."""
    has_table = conn.execute("SELECT to_regclass('schema_migrations') AS t").fetchone()["t"]
    applied = (
        {
            r["filename"]: r["sha256"]
            for r in conn.execute("SELECT filename, sha256 FROM schema_migrations")
        }
        if has_table
        else {}
    )
    done: list[str] = []
    for path in sorted(Path(directory).glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        if path.name in applied:
            if applied[path.name] != digest:
                raise MigrationError(f"applied migration was edited: {path.name}")
            continue
        with conn.transaction():
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (filename, sha256) VALUES (%s, %s)",
                (path.name, digest),
            )
        applied[path.name] = digest
        done.append(path.name)
    return done


def get_or_create_company(
    conn: psycopg.Connection, client_id: str, name: str, ric: str, country: str
) -> int:
    row = conn.execute(
        """
        INSERT INTO companies (client_id, name, ric, country) VALUES (%s, %s, %s, %s)
        ON CONFLICT (client_id, ric) DO UPDATE SET ric = EXCLUDED.ric
        RETURNING id
        """,
        (client_id, name, ric, country),
    ).fetchone()
    return row["id"]


def create_run(
    conn: psycopg.Connection,
    client_id: str,
    company_id: int,
    model_ids: dict[str, str],
    ruleset_version: str,
    research_date: date | None = None,
) -> int:
    row = conn.execute(
        """
        INSERT INTO runs (client_id, company_id, status, research_date, model_ids, ruleset_version)
        VALUES (%s, %s, 'queued', %s, %s, %s) RETURNING id
        """,
        (
            client_id,
            company_id,
            research_date or date.today(),
            Jsonb(model_ids),
            ruleset_version,
        ),
    ).fetchone()
    return row["id"]


def set_run_status(conn: psycopg.Connection, run_id: int, status: str) -> None:
    conn.execute("UPDATE runs SET status = %s WHERE id = %s", (status, run_id))


def insert_source(
    conn: psycopg.Connection,
    client_id: str,
    company_id: int,
    origin: str,
    sha256: str,
    stored_path: str,
    content_type: str,
) -> int:
    row = conn.execute(
        """
        INSERT INTO sources (client_id, company_id, origin, sha256, stored_path, content_type)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (company_id, origin, sha256) DO NOTHING
        RETURNING id
        """,
        (client_id, company_id, origin, sha256, stored_path, content_type),
    ).fetchone()
    if row is not None:
        return row["id"]
    # The source is already stored. Leave it as it is, but never hand one client's row to another.
    existing = conn.execute(
        "SELECT id, client_id FROM sources WHERE company_id = %s AND origin = %s AND sha256 = %s",
        (company_id, origin, sha256),
    ).fetchone()
    if existing["client_id"] != client_id:
        raise SourceOwnerMismatch(
            f"source {existing['id']} already exists under another client_id than {client_id!r}"
        )
    return existing["id"]


def insert_fact(conn: psycopg.Connection, fact: Fact) -> int:
    row = conn.execute(
        """
        INSERT INTO facts (client_id, run_id, source_id, name, payload, location, excerpt,
                           verified, reject_reason)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """,
        (
            fact.client_id,
            fact.run_id,
            fact.source_id,
            fact.name,
            Jsonb(fact.payload),
            fact.location,
            fact.excerpt,
            fact.verified,
            fact.reject_reason,
        ),
    ).fetchone()
    return row["id"]


def _validate_answers(
    conn: psycopg.Connection, run_id: int, answers: Sequence[Answer], fields: Sequence[FieldSpec]
) -> tuple[str, list[Answer]]:
    run = conn.execute("SELECT client_id FROM runs WHERE id = %s", (run_id,)).fetchone()
    if run is None:
        raise InvalidAnswers(f"no run {run_id}")
    value_keys = {f.column_key for f in fields if f.kind == "value"}
    seen: set[str] = set()
    checked: list[Answer] = []
    for draft in answers:
        # Re-validate: model_copy(update=...) skips validation, and nodes may use it.
        a = Answer.model_validate(draft.model_dump())
        checked.append(a)
        if a.run_id != run_id or a.client_id != run["client_id"]:
            raise InvalidAnswers(f"{a.column_key}: answer does not belong to run {run_id}")
        if a.column_key not in value_keys:
            raise InvalidAnswers(f"{a.column_key} is not a value field")
        if a.column_key in seen:
            raise InvalidAnswers(f"duplicate answer for {a.column_key}")
        seen.add(a.column_key)
        if a.fact_ids:
            rows = conn.execute(
                "SELECT id, verified FROM facts WHERE run_id = %s AND id = ANY(%s)",
                (run_id, list(a.fact_ids)),
            ).fetchall()
            found = {r["id"]: r["verified"] for r in rows}
            missing = set(a.fact_ids) - found.keys()
            if missing:
                raise InvalidAnswers(f"{a.column_key}: unknown facts {sorted(missing)}")
            if a.value != ND and not all(found[i] for i in a.fact_ids):
                raise InvalidAnswers(f"{a.column_key}: non-ND answer links an unverified fact")
    return run["client_id"], checked


def save_answers(
    conn: psycopg.Connection, run_id: int, answers: Sequence[Answer], fields: Sequence[FieldSpec]
) -> None:
    """Upsert answers on (run_id, column_key), keeping ids. All or nothing."""
    client_id, answers = _validate_answers(conn, run_id, answers, fields)
    with conn.transaction():
        existing = {
            r["column_key"]: r["id"]
            for r in conn.execute(
                "SELECT id, column_key FROM answers WHERE run_id = %s AND column_key = ANY(%s)",
                (run_id, [a.column_key for a in answers]),
            )
        }
        # Drop links the new draft no longer wants before the value changes, so an answer
        # turning into a real value never still holds a link to an unverified fact.
        for a in answers:
            if a.column_key in existing:
                conn.execute(
                    "DELETE FROM answer_facts "
                    "WHERE answer_id = %s AND fact_id <> ALL(%s::bigint[])",
                    (existing[a.column_key], list(a.fact_ids)),
                )
        for a in answers:
            answer_id = conn.execute(
                """
                INSERT INTO answers (client_id, run_id, column_key, value, comment, rule_trace,
                                     nd_reason)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id, column_key) DO UPDATE SET
                    value = EXCLUDED.value, comment = EXCLUDED.comment,
                    rule_trace = EXCLUDED.rule_trace, nd_reason = EXCLUDED.nd_reason
                RETURNING id
                """,
                (
                    client_id,
                    run_id,
                    a.column_key,
                    a.value,
                    a.comment,
                    a.rule_trace,
                    a.nd_reason.value if a.nd_reason else None,
                ),
            ).fetchone()["id"]
            # Diff flags and links instead of replacing them, so unchanged rows keep their ids.
            conn.execute(
                "DELETE FROM flags WHERE answer_id = %s AND reason <> ALL(%s::text[])",
                (answer_id, list(a.flags)),
            )
            for reason in dict.fromkeys(a.flags):
                conn.execute(
                    "INSERT INTO flags (client_id, answer_id, reason) VALUES (%s, %s, %s) "
                    "ON CONFLICT (answer_id, reason) DO NOTHING",
                    (client_id, answer_id, reason),
                )
            for fact_id in dict.fromkeys(a.fact_ids):
                conn.execute(
                    "INSERT INTO answer_facts (client_id, answer_id, fact_id) VALUES (%s, %s, %s) "
                    "ON CONFLICT (answer_id, fact_id) DO NOTHING",
                    (client_id, answer_id, fact_id),
                )


def get_answers(conn: psycopg.Connection, run_id: int) -> list[Answer]:
    rows = conn.execute("SELECT * FROM answers WHERE run_id = %s ORDER BY id", (run_id,)).fetchall()
    flags: dict[int, list[str]] = {}
    for r in conn.execute(
        "SELECT f.answer_id, f.reason FROM flags f JOIN answers a ON a.id = f.answer_id "
        "WHERE a.run_id = %s ORDER BY f.id",
        (run_id,),
    ):
        flags.setdefault(r["answer_id"], []).append(r["reason"])
    links: dict[int, list[int]] = {}
    for r in conn.execute(
        "SELECT af.answer_id, af.fact_id FROM answer_facts af "
        "JOIN answers a ON a.id = af.answer_id "
        "WHERE a.run_id = %s ORDER BY af.fact_id",
        (run_id,),
    ):
        links.setdefault(r["answer_id"], []).append(r["fact_id"])
    return [
        Answer(
            id=r["id"],
            client_id=r["client_id"],
            run_id=r["run_id"],
            column_key=r["column_key"],
            value=r["value"],
            comment=r["comment"],
            rule_trace=r["rule_trace"],
            nd_reason=r["nd_reason"],
            flags=flags.get(r["id"], []),
            fact_ids=links.get(r["id"], []),
        )
        for r in rows
    ]


def get_facts_for_answers(conn: psycopg.Connection, run_id: int) -> dict[int, list[Fact]]:
    """Facts linked to each answer of a run, keyed by answer id."""
    out: dict[int, list[Fact]] = {}
    for r in conn.execute(
        """
        SELECT af.answer_id, f.* FROM answer_facts af
        JOIN answers a ON a.id = af.answer_id
        JOIN facts f ON f.id = af.fact_id
        WHERE a.run_id = %s ORDER BY af.answer_id, f.id
        """,
        (run_id,),
    ):
        out.setdefault(r["answer_id"], []).append(
            Fact(
                id=r["id"],
                client_id=r["client_id"],
                run_id=r["run_id"],
                source_id=r["source_id"],
                name=r["name"],
                payload=r["payload"],
                location=r["location"],
                excerpt=r["excerpt"],
                verified=r["verified"],
                reject_reason=r["reject_reason"],
            )
        )
    return out
