# Progress

- 01-foundation: config, fake model, schemas, Postgres migrations, local source storage and a stub LangGraph flow exist; one fake company yields a template-shaped row offline.
- Call: `uv run python -m terrascore run --company N --ric R --country CC --fields PATH`; `db.save_answers(conn, run_id, answers, fields)` for writes; `export.rows.answers_to_row` for the row. Tests need `docker compose up -d db` and `.env`.
- Gotchas: nodes using `model_copy(update=...)` skip validation, so `save_answers` re-validates; `client_id` is a string; the evidence cell shows `source_id: location` until 06.
