# Plan

Scope and a "done when" test for each PR, in a fixed order. One PR at a time.
Rules live in `AGENTS.md`, settled choices in `docs/decisions.md`, background in
`docs/context.md`. If this file disagrees with those, they win.

## Workflow for every PR
1. Save the approved spec in `docs/specs/NN-name.md`.
2. A new builder subagent builds it, from the spec path.
3. Offline tests pass.
4. Commit.
5. `/codex:review --base main`, fix, re-review. After 3 failed rounds, stop and ask.
6. The user approves.
7. Push, open the PR, wait for CI green, merge.

The 3 lines in `docs/progress.md` (what exists, what to call, gotchas) are part
of the PR, so nothing is pushed straight to main.

All tests run offline with the fake model and made-up data. The real golden set
and Equileap files live in `reference/`, which is never committed. Prerequisite
for the first push: the GitHub repo and remote exist (the user creates them).

## 01-foundation
**Scope**
- Packaging, `config.py`, `llm.py` with a fake model, `schemas.py`.
- `db.py` and migrations, with `client_id` (a tenant key) on the main tables.
- `nd_reason` in the answer schema and table. Values: not_found, keyword_hit,
  uncertain, source_not_checked. Required when the value is ND, empty otherwise.
  All except not_found must carry a flag.
- `storage.py` on a local folder.
- LangGraph flow with stub nodes and a Postgres checkpointer.
- Lint, pytest, CI workflow, Docker.
- Model IDs are config settings with no default. Do not default to
  `gemini-2.5-flash`: Google directs new projects to newer models. A missing
  model ID raises at startup.
- A made-up fields config for tests. The real `fields.yaml` replaces it in 02a.

**Doc edits in this PR**
- AGENTS.md: fill in Commands; Sheet may be
  read only to find a company's row and to verify a write; "uncertain" is
  rule-defined only (failed evidence check, required source missing, ND keyword
  hit, or an Equileap flag trigger).
- decisions.md: record `nd_reason` (values, required-when-ND rule, flag rule) and
  that the Sheet shows plain ND with the reason at the start of Comment for
  flagged NDs; evals report false NDs by `nd_reason`. Question batches become Q0-Q4, Q6, Q7, Q8, Q9, Q10-Q17, Q18-Q19
  (Q5 confirmed in 02a); the stack line gains Gemini and Anthropic.
- CLAUDE.md: progress lines go inside the PR, not after the merge.
- First `docs/progress.md` lines.

**Done when**
- Setup, run-one-company, test and lint commands work from a clean checkout.
- One fake company produces a template-shaped row offline.
- CI is green.
- A test enforces that only `config.py` reads env vars and only `llm.py` calls a
  model provider.
- A test shows that no model ID has a default value.
- A test rejects an ND with no `nd_reason`, and an ND with a flaggable reason
  (keyword_hit, uncertain, source_not_checked) but no flag.

## 02a-ruleset-config
**Prerequisite:** in `reference/`: the Equileap template, the March 2025
guidelines, the March 2025 Q7 deck and the Q0 naming PDF. Never
`Equileap_SOP_v1.docx`.

**Scope:** `config/equileap/fields.yaml`, `questions.yaml`, `countries.yaml`,
and the `ruleset.py` loader.

**Done when**
- The loader validates all three files.
- The counts are checked against the template first: 276 template columns and
  154 output fields keyed by column_key, including the Q8 and Q8.2 exclusions.
  If they do not match, stop and ask.
- Q5 is confirmed blank in the template, and the Q0-Q4 batch is recorded.
- Gate: the user checks 02a against the SOP (March 2025 guidelines, Q7 deck, Q0
  naming PDF) before 02b starts.

## 02b-rules
**Scope:** `rules/` pure functions.

**Done when**
- Every rule has a test that cites its slide or deck page.
- `rules/` imports nothing that does I/O or calls a model (enforced by a test).
- A missing or unclear rule raises. It is never defaulted or hardcoded.

## 03-evals
**Scope:** scorer, report, planted-error fixtures, baseline store.

**Done when**
- The report is per field, with counts of correct, wrong, false ND (we said ND,
  gold has a value) and missed ND (we gave a value, gold says ND). Never one
  headline percentage.
- Scoring the gold data against itself gives 100%.
- False NDs are also reported by `nd_reason`, with counts.
- A test copy with planted errors has every error caught.
- CI tests use made-up data. The real golden set runs locally from `reference/`.

## 04-ingest
**Prerequisite:** a list of PDFs and URLs for the 8 scored companies.

**Scope**
- Acquire, hash and save every source; parse with PyMuPDF, keeping page locations.
- Plain download first. Firecrawl only as a fallback for web pages that fail,
  called through its API with its key in `.env` (read in `config.py`), behind one
  function in `sources/`.
- This PR adds the Firecrawl dependency, so it also updates the stack line in
  decisions.md.
- The pipeline never receives gold answers, pages or excerpts.
- A migration adds source type, report year, failed fetches and which sources a
  run used (01 has no columns for these).
- Store source paths relative to the storage root, so storage can move without
  breaking old rows.

**Done when**
- The same input twice gives the same hashes; a changed page is a new snapshot.
- Page numbers and URLs resolve to the saved text.
- A failed fetch is recorded and flags the answers that need it. It does not stop
  the whole company.

## 05-extraction
**Scope**
- Locate (Gemini), extract (Claude), verify, decide, flag, save to Postgres, wired
  in `graph.py` by dependency batch.
- ND keyword check.
- `nd_reason` set on every ND.
- Langfuse, and model IDs recorded on every run.

**Done when**
- All 8 scored companies run end to end.
- Every fact has a source, a location and an excerpt found verbatim in the saved
  source. 100%, no exceptions.
- No unflagged ND where a required source was not checked.
- `rule_trace` is stored on every answer.
- The run reports how many facts verify rejected.
- Results are saved as the first baseline, and the user approves it.

## 06-sheets-output
**Scope:** `export/sheets.py` via gspread, one batch write per company, one row per
company matching Equileap's Template tab.
- All 276 columns stay in their original order and position, with the template's
  header rows copied exactly.
- Write only the 154 fields from `fields.yaml`, matched by column_key, never by a
  hardcoded column number.
- Every other column stays blank: no formulas, previous values, outlier checks or
  review columns.
- A rerun updates the company's row. It never adds a duplicate.
- The Sheet is read only to find the row and to verify a write.
- The Sheet always shows plain ND. For flagged NDs, Comment starts with a short
  reason.
- Evidence and excerpt entries need a separator that cannot appear inside an
  excerpt.

**Done when:** one company's row is written and read back, all 154 fields are in the
right columns, and nothing is in the others.

## 07-registries
**Scope:** UK GPG and WGEA in `sources/`. Answers that need another registry are
flagged.

**Done when**
- Saved registry responses give the expected values offline.
- A company absent from a registry is recorded as not found, never as a clean result.
- A question that needs an unsupported registry is flagged.

## 08-controversies
**Scope**
- Equileap's 9 query templates (slide 103) and the 6 controversy fields. Always flagged.
- Firecrawl search behind one function in `sources/`, so it can be swapped. Key in
  `.env`. Called through its API, not MCP.
- Every page used is saved as evidence.
- The 2-year window counts from the run's research date. Equileap's relevance
  rules apply, not only the date. If those rules are missing from
  `config/equileap/`, stop and ask.

**Done when**
- Tests use saved sample responses. No live calls in CI.
- A failed search or an unreadable page produces a flag. It is never recorded as
  "no controversies found".
- A case outside the window, or irrelevant under Equileap's rules, is excluded.
- Swapping the search provider changes one module.

## 09-review-page
**Scope:** Streamlit `review/app.py` reading Postgres. Values are Approved,
Corrected, Flagged. Decisions are append-only. The reviewer is saved on every
decision. Runs locally only until 10 adds access control.

**Done when**
- A decision never updates or deletes an earlier row (test).
- Every decision row has a reviewer.
- The page shows value, source, location, excerpt, `rule_trace` and flag for each
  answer.

## 10-queue-deploy
**Scope:** Redis + RQ, `worker.py`, one job per company, Docker, Cloud Run, and
access control for the review page. Hosting and GCP details stay open until the
10 spec.

**Done when**
- One company runs through the queue locally.
- A failed job is visible and never retried silently.
- A second job for the same company cannot run while one is active, with a test.
- The deployed image runs one company.
- The review page is reachable only by authorised users.
