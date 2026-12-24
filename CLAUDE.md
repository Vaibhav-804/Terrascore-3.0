@AGENTS.md

## Build workflow (main session only)
- One branch at a time, in the order in docs/plan.md.
- Plan first. Save the approved spec in docs/specs/ before any code.
- Start a new subagent for each branch. Give it the spec path.
- Do not write feature code or read full logs in the main session.
- After the build: tests pass > commit > /codex:review --base main >
  fix > re-review. After 3 failed rounds, stop and ask me.
- Push, open a PR and merge only after I approve and CI is green.
- Each PR adds 3 lines to docs/progress.md inside the PR: what exists,
  what to call, gotchas.

## If you are a builder subagent
- Build only your spec. Do not start other branches, push or merge.
- Return a summary of 10 lines or fewer.