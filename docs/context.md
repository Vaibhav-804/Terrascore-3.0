# Context

Background for anyone new to this repo. Rules live in `AGENTS.md`, settled
choices in `docs/decisions.md`. If this file disagrees with either, they win.

## What we are building
Equileap rates listed companies on gender equality. Its researchers read annual
reports, sustainability reports, company websites and registries, then fill one
wide spreadsheet row per company. Terrascore fills that row automatically, with
evidence a reviewer can check.

The customer is Equileap. v3 is a pilot, judged on their own hand-researched
sample. Nobody at Equileap reviews live yet.

## What a good result looks like
Each question block has an answer, its source, a word-for-word excerpt and a
comment. A wrong answer with no flag is the worst outcome, because nobody will
look at it again. A flagged ND is acceptable.

## Why ND is the hard part
ND means "not disclosed", and it is a real, scored answer. Two cases look the same:
- True ND: the company does not publish it.
- False ND: it is published and we missed it.
Most of the design exists to separate these two.

## What earlier versions taught us
- **V1** split reports into chunks and searched them (RAG). About half of a
  20-question test was wrong: chunks were missed and tables were broken.
- **V2** gave the full document to Gemini to find passages, then Claude to answer.
  That core was right and v3 keeps it. Its problems:
  - The rules sat in prompts, so the LLM did conversions and judgement calls.
  - It read PDFs only. Equileap often puts company websites first.
  - Its confidence score could not tell a true ND from a missed answer.
  - It was never scored against Equileap's data, so do not quote its accuracy.
  - Nothing was saved: no run history, no review decisions.
- v3 is a new repo. V2 code is not here. Do not assume it exists.

## Example of the split between LLM and rules
Report text: "Birth parents receive 16 weeks at full pay after 12 months' service."
- The LLM extracts: 16 weeks, 100% pay, birth parents, 12-month condition, plus
  the source, page and excerpt.
- A Python rule decides what goes in the template and records which rule it used.

## Words we use
- **Block:** the columns for one question, such as Q7.
- **column_key:** Equileap's machine name for a template column.
- **Fact:** something an LLM extracted, with evidence. Not an answer.
- **Answer:** the final value a rule produced for one column.
- **Flag:** a reason a person should check an answer.
- **Golden set:** the sample companies Equileap researched by hand.
- **SOP:** Equileap's March 2025 guidelines, Q7 deck and Q0 naming PDF.
- **AR / SR:** annual report / sustainability report.