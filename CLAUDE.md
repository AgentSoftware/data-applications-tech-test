# CLAUDE.md

Instructions for Claude Code working in this repository. The brief is `TASK.md`, and the plan is in Jira (project KAN; epics KAN-4 to KAN-7).

## Scope
- Build only what `TASK.md` asks for. If an idea isn't in the brief, add it to "What I'd do next" in `NOTES.md` instead of building it.
- Time budget is 3–4 hours in total. Prefer a small pipeline that works end to end, with tests, over a broader one.
- Optional items (the API, the reverse lookup, next week's snapshot) are write-up only unless the human says otherwise.

## Hard rules
- **Never modify anything under `data/`.** Treat the snapshot as a third-party source: read it, never fix it in place.
- **Never write `NOTES.md`.** The brief requires the candidate to write it. Suggest points in chat only: end any response that has something worth noting with a clearly marked **📝 NOTES.md candidates** block. In it, group the points under the `NOTES.md` heading they belong to, so the candidate can decide whether to use them.
- **`REVIEW.md` documents the chart as received.** Don't change `kubernetes/helm/` until the review is committed on its own (KAN-15).
- **No secrets** in code, values files, artifacts or commits. Chart credentials come from a Kubernetes Secret, and examples use placeholders.
- **Don't claim something works without running it.** Run `pytest` (and `ruff check .`) before saying a change is done, and paste the real result. If something wasn't run, say so.

## Data quality
- Bad data must never reach the output silently. Every record that is dropped, fixed or can't be followed gets a reason code, is counted in the data quality report, and quarantined where that makes sense.
- Domain decisions (what counts as a person, what "current" means, how to match registration numbers, what to do with chains that can't be followed) live in `artifacts/spec.md`. Follow it. If the data contradicts it, stop and ask rather than quietly changing the rule.

## Stack and layout
- Python 3.11+, standard library first. Add a dependency only when it clearly earns its place (e.g. `psycopg` for the Postgres load).
- Code goes in `src/psc_pipeline/` and tests in `tests/`. Run it with `python -m psc_pipeline`.
- Configure through CLI flags with environment-variable fallbacks (`INPUT_PATH`, `OUTPUT_DIR`, `DATABASE_URL`, `PSC_DRY_RUN`, `LOG_LEVEL`), so the Helm chart can configure the job with env vars.
- Tests use small synthetic fixtures (e.g. the `ZZ000001 → ZZ000002 → ZZ000003` example from `TASK.md`), not the full sample, except for one end-to-end test.

## Commands
```
python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
pytest
ruff check . && ruff format --check .
python -m psc_pipeline --help
python -m psc_pipeline --database-url postgresql:///psc_pipeline_dev   # full run into a local DB
PSC_TEST_DATABASE_URL=postgresql:///psc_pipeline_test pytest      # include the Postgres tests
```

## Working style
- Keep changes small and tied to one Jira ticket. Put the ticket key in commit messages (e.g. `KAN-10: ...`).
- When a choice is the human's to make (a domain rule, or which chart problems to leave unfixed), present the options with a recommendation instead of picking silently.
- Log notable prompts, and any AI output the human corrected or rejected, in `artifacts/prompts.md`.
