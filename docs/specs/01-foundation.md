# Spec 01-foundation

## Goal
A runnable skeleton: config, fake model, schemas, Postgres tables, local source storage and a LangGraph flow of stub nodes. One fake company runs offline and yields a template-shaped row. Nothing here knows an Equileap rule.

## Files
- `pyproject.toml`, `uv.lock`, `.python-version` (3.13), `Dockerfile` (python:3.13-slim, uv), `docker-compose.yml` (Postgres 17 with `terrascore` and `terrascore_test`; `docker/initdb/01-test-db.sql` creates `terrascore_test`), `.github/workflows/ci.yml` (Postgres service, `uv sync --frozen`, ruff check, ruff format --check, pytest, docker build). `.gitignore` gains `data/`.
- `.env.example`: working local values, no secrets: `DATABASE_URL`, `TEST_DATABASE_URL`, `GEMINI_MODEL=fake-locate`, `ANTHROPIC_MODEL=fake-extract`, `STORAGE_DIR=./data/sources`. `cp .env.example .env` is the only setup step. `config.py` reads the `.env` file itself, with no dotenv dependency.
- `src/terrascore/`: `config.py`, `llm.py`, `schemas.py`, `db.py`, `storage.py`, `graph.py`, `nodes/` (one stub per step), `export/rows.py`, `__main__.py`.
- `migrations/0001_init.sql`, `migrations/0002_ownership_and_verification.sql`; `tests/` with `fixtures/fields.yaml`, about 8 made-up fields in 2 blocks, each block with value, evidence, excerpt and comment fields. The real config replaces it in 02a.
- `.claude/agents/builder.md` is approved in this branch.
- Dependencies (approved by approving this spec): langgraph, langgraph-checkpoint-postgres, psycopg[binary], pydantic, pyyaml; dev: pytest, ruff.

## Schemas (`schemas.py`, Pydantic)
- `NdReason`: not_found, keyword_hit, uncertain, source_not_checked. `ND = "ND"`.
- `FieldSpec`: column_key, label, block, kind (value, evidence, excerpt, comment). Evidence, excerpt and comment are template columns shared by a whole block. Only value fields get answers.
- `Fact`: id, client_id, run_id, source_id, name, payload (dict, may hold several parts such as weeks, pay rate and who qualifies), location, excerpt, verified (bool), reject_reason. Location and excerpt are non-empty; reject_reason is required when verified is false and empty when true.
- `Answer`: id, client_id, run_id, column_key, value (str, never None), comment, rule_trace (non-empty), nd_reason, flags (list of str), fact_ids (list of int). The validator rejects: ND with no reason; a reason on a non-ND value; any reason except not_found with no flag. An empty string is allowed, for a field left blank on purpose, and needs its rule_trace.
- `RunState` (TypedDict): client_id, run_id, company_id, completed (step names), drafts (list of `Answer`, small values only). No document text.

## Tables (`0001_init.sql`, `0002_ownership_and_verification.sql`)
`client_id` is NOT NULL on every table except `schema_migrations`. LangGraph's checkpoint tables have no client_id: they are reached only through a run, which has one.
- `companies`: name, ric (stock ticker code), country; unique (client_id, ric).
- `runs`: company_id, status (queued, running, succeeded, failed), research_date, model_ids (jsonb), ruleset_version (sha256 of the fields file until 02a gives a version).
- `sources`: company_id, origin (URL or path), sha256, stored_path, content_type, fetched_at; unique (company_id, origin, sha256).
- `facts`: run_id, source_id, name, payload (jsonb), location, excerpt, verified (bool), reject_reason. Rejected facts are kept, because "uncertain" answers quote them and 05 counts them.
- `answers`: unique (run_id, column_key); value TEXT NOT NULL, comment, rule_trace, nd_reason. CHECK `(value = 'ND') = (nd_reason IS NOT NULL)`: without NOT NULL a NULL value would pass this check.
- `answer_facts` (answer_id, fact_id): a trigger rejects a link from a non-ND answer to an unverified fact. An ND answer may link rejected facts.
- `flags`: answer_id, reason. `schema_migrations`: filename, sha256, applied_at.

Rules added by `0002_ownership_and_verification.sql`, all enforced by the database (0001 is not edited):
- Client: a run and a source have their company's client; a fact has its run's and its source's; an answer has its run's; a flag has its answer's; a fact link has its answer's and its fact's. Composite foreign keys on (id, client_id) enforce this, and stop a parent's client changing under its children.
- Company: a fact's source belongs to the same company as its run.
- Run: a fact link joins an answer and a fact of the same run.
- Moves: a run or source cannot change company once it has facts. An answer or fact cannot change run while linked.
- Not checked: rows created under 0001 before 0002 is applied. No real data existed then, so 0002 does not validate them.
- Verification: a non-ND answer cannot link an unverified fact. This is checked when a link is added or changed, when an answer's value changes and when a fact is unverified.

## Functions
- `config.py`: `get_settings(env_file=Path(".env"), environ=None) -> Settings` (frozen dataclass; the optional arguments let tests avoid the real environment). Required: DATABASE_URL, GEMINI_MODEL, ANTHROPIC_MODEL, STORAGE_DIR. No model-ID default; a missing one raises `ConfigError` at startup. API keys optional until a real model is used. `get_test_settings()` reads TEST_DATABASE_URL.
- `llm.py`: `ModelClient` Protocol with `complete(role: Literal["locate","extract"], prompt: str, schema: type[T]) -> T`. `FakeModel(script)` returns the scripted dict parsed into `schema`; an unscripted prompt or invalid output raises. No real provider until 05.
- `db.py`: `connect(url)`; `migrate(conn, dir) -> list[str]` (one transaction per file, records applied files, raises if an applied file changed); `get_or_create_company(conn, client_id, name, ric, country) -> int`; `create_run`; `set_run_status(conn, run_id, status)`; `insert_source`; `insert_fact`; `save_answers(conn, run_id, answers, fields) -> None` (`fields` is needed to check each answer is for a value field); `get_answers(conn, run_id)`; `get_facts_for_answers(conn, run_id)`.
- `insert_source` inserts a source, or, when the (company, origin, sha256) row already exists for the same client, updates its stored path and returns the existing id. If the row exists under another client_id it raises `SourceOwnerMismatch` and leaves the stored path unchanged.
- `save_answers` validates every answer (column_key is a value field, fact links verified when non-ND), then in one transaction upserts each answer on (run_id, column_key), keeping its id. Flags and fact links are diffed, not replaced: new ones are added, ones no longer wanted are removed, and unchanged flags keep their ids while unchanged links (`answer_facts` has no id column) are left in place. Links no longer wanted are removed before the value changes. Nothing is written if any answer is invalid. Rerunning it with the same drafts changes nothing.
- `storage.py`: `save_source(settings, client_id, content: bytes, ext) -> SavedSource(sha256, path)` writes `<settings.storage_dir>/<client_id>/<sha256[:2]>/<sha256><ext>`, no rewrite if present; `read_source(path) -> bytes`.
- `graph.py`: `build_graph(settings, conn, model, fields) -> CompiledGraph`, fixed order acquire, parse, locate, extract, verify, decide, flag, save. `decide` drafts answers into state; `flag` may change `nd_reason` and add flags; `save` calls `save_answers`. The Postgres checkpointer opens its own connection from the settings, thread id = run_id. `close_graph(graph)` closes that connection; callers must call it when done. Stub `decide` drafts one ND/not_found answer per value field.
- `export/rows.py`: `load_fields(path) -> list[FieldSpec]` reads a fields YAML; `answers_to_row(fields, answers, facts_by_answer) -> dict[str, str]` in config order. A value field takes its answer's value and raises if it has none. The block's evidence, excerpt and comment cells are filled from the block's answers and their linked facts (the evidence cell is `source_id: location` for now, because `Fact` carries no source origin; excerpt text and comment text follow; all joined with `; `. 06 sets the real format and the Comment-reason prefix for flagged NDs).
- `__main__.py`: `uv run python -m terrascore run --company NAME --ric RIC --country CC --fields PATH [--client-id ID]` (client id defaults to "default") prints the row as JSON. It uses `FakeModel`; the model IDs are recorded on the run.
- `__main__.py`: `run_company(settings, conn, *, client_id, company, ric, country, fields_path) -> dict[str, str]` does the run behind that command: gets or creates the company, creates the run, marks it running, runs the graph, marks it succeeded and returns the row. If `build_graph`, the checkpointer or the graph fails, the run is marked failed and the error is re-raised. The checkpointer connection is closed either way.

## Tests (offline, behaviour names)
- Config: missing model ID raises; no model-ID default. `get_test_settings` refuses to run when: either database URL does not state both its host and its database name (nothing is guessed from PGDATABASE, PGUSER or the user name); the test database equals the dev one, is not a postgresql URL, is not named `*_test`, has a query string, or is on a non-local host; or the development database name ends in `_test`. Before any DROP, the test fixture checks on the live connection that `current_database()` ends in `_test` and that `conn.info.hostaddr` is a loopback address (a PGHOSTADDR override cannot slip past). The guard test creates its own uniquely named database, never drops one it did not create, and drops its own afterwards. No test needs the development database to exist.
- Enforcement: only `config.py` touches env vars; only `llm.py` imports a model provider (source scan).
- Schemas: ND without reason rejected; non-ND with reason rejected; keyword_hit, uncertain, source_not_checked without a flag rejected; not_found without a flag accepted; an unknown `kind` rejected.
- Kinds: an answer for a non-value field is rejected by `save_answers`; the row builder fills evidence, excerpt and comment from the block's answers and facts, and those cells are shared by every value field in the block.
- Values: NULL value rejected by the database; empty string with a rule_trace accepted; empty rule_trace rejected; the row builder raises when a value field has no answer; raw SQL ND without reason and reason on non-ND both rejected.
- Facts payload: a multi-part payload round-trips; the table has no `value` column.
- Verification: a rejected fact is stored with its reason; unverified with no reason rejected; a non-ND answer linking an unverified fact is rejected; an ND answer may link it.
- Save: `flag` changing `nd_reason` and adding flags reaches the database; one invalid draft means nothing is written; rerunning `save` leaves the same rows and ids, flag ids included, with no duplicates.
- Companies: the same ric twice reuses the row; the same ric under another client is a separate row; a second run of the same company creates a new run on the same company.
- Database: every table except `schema_migrations` has client_id NOT NULL; migrations apply once and rerun as a no-op; an edited applied file raises; a failing file leaves nothing behind.
- Sources: inserting the same source again for the same client updates its stored path and returns the same id; inserting it under another client raises and leaves the stored path unchanged.
- Storage: same bytes give the same path; different bytes differ; path sits under the client folder.
- LLM: scripted output parses; unscripted prompt raises; invalid output raises.
- Graph and end to end: nodes run in the fixed order; state holds only IDs and small values; a checkpoint exists after the run; one fake company yields a row with every key in config order; outbound non-local connections are blocked in tests.
- Tests use their own database (`TEST_DATABASE_URL`), never the development one.

## Doc edits in this PR
As listed under 01 in `docs/plan.md`: AGENTS.md (Commands, layout additions, Sheet read rule, "uncertain" rule), decisions.md (`nd_reason`, Q0-Q4 batches, stack gains Gemini and Anthropic), CLAUDE.md (progress lines inside the PR), `docs/progress.md` (3 lines).

## Done when
From a clean checkout, `cp .env.example .env`, then setup, run-one-company, test and lint commands work; one fake company produces a template-shaped row offline; CI is green; all tests above pass.

## Out of scope
Real model calls, `fields.yaml` or any Equileap rule, `rules/`, parsing PDFs, fetching, Sheets, registries, the review decisions table, Redis and RQ, Langfuse, Cloud Run, source type, report year and failed fetches (04).

## Confirmed decisions
- `config.py` parses `.env` itself, so there is no dotenv dependency.
- `save_answers` upserts and keeps answer ids, so later review decisions can point at them.
- The non-ND-needs-verified-facts rule lives in a database trigger as well as in `save_answers`.
- The triggers do not lock rows, so two transactions running at once (one linking a fact, one unverifying it) could both commit. This race is accepted because one job works on a company at a time.
- The checkpointer's own connection and the `.env.example` run are covered by the end-to-end run and the done-when, not by separate tests.
