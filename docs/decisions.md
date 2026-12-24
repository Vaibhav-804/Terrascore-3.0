# Decisions

One line each. Do not reopen these without asking.

## Pipeline
- Fixed LangGraph flow, not an agent. The order of steps never depends on a model.
- Full documents go to the locate step. No RAG, no pgvector: a missed chunk looks like a true ND.
- LLMs extract facts; `rules/` computes the answers. Models get arithmetic wrong silently.
- Questions are batched by dependency: Q0-Q4, Q6, Q7, Q8, Q9, Q10-Q17, Q18-Q19 (Q5 confirmed in 02a).
- No repeated runs for self-consistency: it costs 3x and does not separate ND from missed.
- Flags come from Equileap's triggers, evidence checks and the ND keyword check, never a model's own confidence.
- ND keyword check: if a question's keywords appear in the text of an ND answer, flag it with the page.
- Review happens after the run, from Postgres. The graph does not pause for it.

- Every ND answer stores `nd_reason`: not_found, keyword_hit, uncertain, source_not_checked. Required when the value is ND, empty otherwise. All except not_found must carry a flag.

## Sources
- Input is a list of PDFs and URLs per company. Automatic source discovery is parked.
- Every source is saved and hashed when fetched, because web pages change.
- Registries: UK GPG and WGEA only. Answers that need another registry are flagged.
- Controversies: Equileap's 9 query templates (slide 103), cases up to 2 years old, always flagged.

## Equileap rules
- Authority: the March 2025 guidelines, the March 2025 Q7 deck and the Q0 naming PDF.
- The old EM deck (Dec 2023) loses every conflict. Its three adopted rules are always flagged.
- `Equileap_SOP_v1.docx` is not Equileap's. Do not use it.

## Output
- 154 fields: each Q0-Q19 block from its first field through Comment, plus 6 controversy fields.
- No template formulas. Q8 and Q8.2 statutory-leave and final-evaluation fields are not produced.
- The Sheet shows plain ND; for a flagged ND the reason starts the Comment. Evals report false NDs by `nd_reason`.
- Google Sheets via `gspread`, one batch write per company. No MCP in the pipeline.

## Evals
- Golden set: Equileap's sample only. 8 companies scored.
- CJ Corp and Fila are not scored because their columns are shifted. Korea rules are therefore untested.
- Report results per field with counts. Count true ND and false ND separately.
- All 8 have no controversies, so evals can catch false cases but not missed ones.

## Stack
- LangGraph, LangChain, Gemini (locate), Anthropic (extract), Postgres, Redis + RQ, Pydantic, PyMuPDF, Langfuse, gspread, Streamlit, pytest, Docker, GitHub Actions, Cloud Run.
- Redis holds only the queue. One job per company.
- Model IDs live in config and are recorded on every run.