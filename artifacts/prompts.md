# Prompt and decision log

Key prompts given to Claude Code, and where I stepped in to correct, reject or redirect what it produced. This is a working log, not a tidy one.

<!-- Add to this as you go. For each entry: what I asked, what the AI produced, and what I kept, changed or rejected and why. -->

## Planning (KAN-4)

**Prompt:** asked Claude Code to read `README.md` and `TASK.md` and plan the work in Jira.

**What it produced:**
- A quick profile of the sample data: malformed lines, a totals trailer record, about 11.8k ceased records, and inconsistent corporate registration numbers.
- A first-pass list of candidate chart problems.
- An 18-task plan with estimates (`planning/plan.md`, `planning/jira-import.csv`).

**Where I stepped in:**
- **Estimates:** the first plan came to about 7h 50m against the brief's 3–4h limit. I asked about the trade-offs of tightening it and chose a 13-task version of about 4h 30m. The cuts:
  - merged tickets
  - data quality thresholds are reported but don't fail the run
  - only the high-severity chart problems get fixed
- **Hand traces:** the plan said to hand-trace "3 real companies". I asked whether the brief said that. It didn't: the number was the AI's own, so I made it my call (1–2) in KAN-14.
- **Created in Jira:** the tightened plan, as KAN-4 to KAN-20.

## Setup (KAN-8)

**Prompt:** asked Claude Code to start KAN-8 on my fork.

**What it produced:**
- The branch `feat/psc-pipeline`.
- The Python skeleton: a CLI with env-var fallbacks that match the chart's config, and smoke tests.
- `CLAUDE.md`, with rules: never touch `data/`, never write `NOTES.md`, commit the review before changing the chart, run the tests before claiming done.

## Data profile and spec (KAN-9)

**Prompt:** asked Claude Code to start KAN-9.

**What it did:**
- Profiled the data with throwaway checks first, then wrote `scripts/profile_snapshot.py` so the numbers can be reproduced (`data-profile.json`).
- Put four domain decisions to me as options, each with a recommendation.

**Where I stepped in:**
- **What counts as a person.** I didn't accept the recommendation straight away: I asked what TASK.md and README.md actually say. The answer is nothing specific; the brief leaves it to the candidate ("what counts as a person… make a sensible call and say why"). The background ("the people behind a company") points to natural people. I then chose: natural people plus redacted super-secure persons, with legal persons and corporate beneficial owners shown as non-person controllers.
- **The other three decisions:** I chose to show chains that can't be followed in the response, to visit each company once with no depth cap, and to show each person once at the lowest level.

**AI errors caught along the way:**
- An ad-hoc check claimed 4,235 people appear at more than one company. The reproducible script showed **409**: the first check had grouped them incorrectly. Claude flagged the correction itself, but it's a reminder not to trust one-off numbers.
- Claude's first UK-jurisdiction check treated `Gbr`/`Gb-Eng` as foreign. Fixing it surfaced a real risk: **30 US registration numbers equal unrelated UK company numbers**, so matching on the number alone would follow chains to the wrong companies.
- Two "about" figures in the write-up (about 490 and about 400) were checked against the JSON and corrected to 485 and 341.
- **Duplicates.** I questioned whether the 476 "duplicate_identical" records were people who should be unique, and what keys could tell them apart. They turned out to be the same registration record repeated: identical `links.self`, `etag` and content. Following the question up surfaced a gap Claude had missed: **44 people registered twice at the same company with different control natures**. The spec would have silently kept one record of each pair. I approved merging them with the union of their control natures, and the label was renamed to `repeated_identical_record` so nobody else reads it as duplicate people.

## Ingest and normalise (KAN-10)

**Prompt:** asked Claude Code to start KAN-10.

**What it produced:**
- `normalise.py`: pure rules (company numbers, dates, jurisdiction, person key).
- `ingest.py`: parse, validate, quarantine with reason codes, drop repeated records.
- `classify.py`: split records by kind, keep only current ones, follow or explain corporate PSCs, merge same-person registrations.
- `quality.py`: the counters behind the data-quality report.
- 74 tests.

**How the AI's work was checked:**
- **Independent cross-check.** The pipeline and `scripts/profile_snapshot.py` were written separately. On the real sample they agree on every count: 3 quarantined, 476 repeats dropped, 715 company numbers fixed, 11,726 ceased records excluded, identical corporate-edge outcomes and 44 merges. The trailer also reconciles. This is now a permanent test (`tests/test_sample_reconciliation.py`).
- **Mutation check.** The jurisdiction rule and the control-nature merge were deliberately broken. The tests failed both times, so they really test the rules.

**Errors caught along the way:**
- Claude's own first draft counted a repeated record's fixes twice, because it checked for repeats after counting fixes. Claude caught and restructured this before running the tests.
- One test was wrong rather than the code: a "truncated" record wasn't actually truncated, because the synthetic record was shorter than the cut point.
- The cross-check surfaced a label mismatch between the profiler and the spec. It was aligned to the spec's `foreign_number_collision`.

## Ownership chains into levels (KAN-11)

**Prompt:** asked Claude Code to start KAN-11.

**What it produced:**
- `resolve.py`: a breadth-first walk with a visited set, cycle detection using strongly connected components (iterative, so deep chains can't hit Python's recursion limit), each person listed once at their lowest level, and a safety cap.
- 16 new tests, including the TASK.md Ada/Bo/Cy example, cycles, self-ownership, diamonds and truncation.

**Where I stepped in:**
- **Output shape.** Claude asked how to show a person who controls the company through two companies at the same level. I asked whether the spec came from TASK.md. It doesn't: TASK.md says "the exact shape of your output is up to you", and Claude admitted it had not marked its own output shape as a proposal. Section 6 is now marked **(default)**. I chose a per-company `via`, so each company's control natures stay with that company.
- **Titles in names.** While checking the real output, Claude noticed names include titles. Measuring it showed 61 people appearing as both "Mr X" and "X". I chose to build the identity key from `name_elements` without the title. Same-company merges went from 44 to 49, and people found at more than one company from 409 to 450. The profile, spec and tests were all updated, and the pipeline and profiler still agree.

**How the AI's work was checked:**
- **Cross-check.** On the real sample the resolver agrees with the profiler: maximum depth 22, 137 companies on a cycle, 19 that own themselves, no truncation.
- **Suspicious result investigated.** No record had more than 4 levels with content, even though chains are 22 deep. Tracing the deepest chain by hand showed it's correct: 22 holding companies with no persons, ending in a "no individual or entity with significant control" statement at level 22.
- **Mutation check.** Disabling cycle flagging failed 4 tests; disabling the lowest-level dedupe failed 2.

## Serving output and Postgres load (KAN-12)

**Prompt:** asked Claude Code to commit KAN-11 and start KAN-12.

**What it produced:**
- `output.py`: an atomic JSONL writer, and a Postgres load that builds `company_psc_new` (COPY, then the primary key), refuses an empty table, and swaps it in within one transaction.
- `pipeline.py`: runs ingest → classify → resolve → write → load.
- The CLI is wired up: it exits non-zero on any failure, so a failed CronJob run shows as failed.

**Environment checks along the way:**
- Claude found that Docker, kind, helm and kubectl aren't installed, and flagged it early because KAN-15 to KAN-17 need them.
- It used the local Postgres 19 through dedicated `psc_pipeline_dev` and `psc_pipeline_test` databases.

**How it was checked:**
- **Load behaviour:** Postgres tests cover the primary-key lookup, a full replace on reload, a failed load leaving the previous table intact with no leftover staging table, and an empty output never replacing the table. They're skipped unless `PSC_TEST_DATABASE_URL` is set.
- **Acceptance check:** a full CLI run into the dev database took 2.7s for 29,125 rows. A second run was idempotent. `EXPLAIN` shows an index scan on `company_psc_pkey` for the single lookup.

**Errors caught along the way:**
- Claude's first draft passed a bound parameter to `COMMENT ON TABLE`, which Postgres doesn't allow. It switched to a safely quoted literal before running anything.

**Noted for the API:**
- Lookups need the requested company number normalised the same way as the data.

## Data quality report (KAN-13)

**Prompt:** asked Claude Code to commit KAN-12 and start KAN-13.

**What it produced:**
- `report.py`, which writes `output/dq_report.json` and `output/quarantine.jsonl` (raw line, line number, reason).
- A two-line summary in the logs.
- **Trailer reconciliation.** A gap between the publisher's totals and the accepted records is only OK if the quarantined records can explain it.
- **Thresholds,** each set from the sample with headroom: quarantine rate ≤ 0.1%, corporate PSCs that can't be followed ≤ 15%, no conflicting repeats, no truncated responses. A breach makes the report's status "attention" and logs a warning, but doesn't fail the run (agreed scope cut).

**Errors caught along the way:**
- **Report order.** Running it showed the report was written *after* the database load, so a failed load would leave no report, which is exactly when you'd want one. It now writes the report first and updates it after the load. A test covers the case where the load fails.
- **A wrong test.** It assumed 3 of 100 quarantined lines was fine, but that's a 3% rate, which really does breach the 0.1% threshold. The report was right and the fixture was fixed.

**How it was checked:**
- On the real sample, the report's counts match the independent profile for accepted, current and ceased records by kind, and for corporate PSC outcomes.
- All three trailer totals reconcile, and the status is "ok".

## End-to-end test and hand trace (KAN-14)

**Prompt:** asked Claude Code to commit KAN-13 and move on to KAN-14.

**What it produced:**
- **End-to-end test** (`tests/test_e2e.py`). It runs the real CLI as a subprocess, as the CronJob would, on a 14-line readable fixture (`tests/fixtures/`, described line by line in its README). The fixture covers the TASK.md Ada/Bo/Cy chain, dirty company and registration numbers, a ceased PSC, a repeated record, a truncated line, a foreign corporate owner, a cycle, a statement-only company and trailer reconciliation.
- **Other end-to-end tests:** configuration through env vars (as the chart does it), a missing input file failing the job, and the full CLI → Postgres → single lookup.
- **`artifacts/hand-trace.md`:** step-by-step `gzcat` + `jq` instructions with blank tables. No pipeline code is used.

**Decisions I made:**
- **Two companies to trace:** `09848973` (a plain 3-level chain) and `02907123` (an ownership cycle).
- **I run the hand trace myself,** not Claude, so a human checks the AI's output. Claude wrote and test-ran the commands but deliberately didn't fill in any answers.

**Surprise:** the tiny fixture breaches two thresholds (1 of 14 lines quarantined; 1 of 5 corporate PSCs unresolved). That's correct behaviour, so the end-to-end test now asserts it: the breaches are reported and logged as warnings, and the job still exits 0 (the KAN-13 scope cut).

## Hand trace result: middle-name identity fix (KAN-14)

**What happened:** I ran the hand trace myself and reported that neither company matched the pipeline.

**What Claude found when it checked my trace against the raw data:**
- **`02907123` (cycle):** the pipeline was right. My trace stopped at level 0, which has only corporate PSCs; following them gives Tomkaford Florentino at level 1 and Arvo Durrihy at level 2, with the cycle between 07370176 and 06340948.
- **`09848973`:** two differences were the "once, at the lowest level" rule working as designed (Georgia Pinoby and Mihael Mace appear again higher up the chain). The third was a **real bug**: "Georgia Pinoby" (level 0) and "Georgia Ferdinand Pinoby" (level 2) have the same birth month and are almost certainly one person, but the identity key included the middle name, so the response listed them twice. None of the tests had caught it.

**Measured across the sample:** 20 responses had the same forename, surname and birth month with the middle name missing on one side; 2 had genuinely different middle names.

**Decision (mine):** match when middle names are compatible (equal, or one missing). Different middle names stay separate.

**Change:** `normalise.identity` + `PersonIndex`, used for both the same-company merge and cross-level de-duplication; spec section 5 and the profile updated; the profiler re-implements the rule independently (grouping, not an index) and agrees (50 same-company merges). A mutation check (strict middle names) fails 4 tests, including the sample cross-check.

## Chart review (KAN-15)

**Prompt:** asked Claude Code to start KAN-15 once `helm` was installed.

**How it worked:**
- **On a scratch copy,** so the chart under review stayed untouched.
- **`helm dependency build`** fails as shipped (the repo isn't defined). It pulled the pinned subchart directly rather than adding a repo to my Helm config.
- **`helm lint`** passes, which proved nothing about the real problems.
- **`helm template`** rendered the chart, and each claim was checked against the subchart's own `values.yaml` and templates and against what the pipeline reads.

**Checking the ticket's list:** the Jira ticket listed candidate problems, written by the AI at planning time. Each was verified against the render rather than copied across. The review also found a few the list missed: the database is unreachable because of a timeout-less wait loop, the run's output and data-quality report are thrown away (`OUTPUT_DIR` isn't mounted), the subchart's Postgres 13 is end of life, and there's no schedule time zone.

**Evidence labels:** what was seen in the render is marked *verified*. What depends on cluster behaviour (the API rejecting a bool env value, Postgres refusing to start without a password) is marked *expected*, to confirm on kind in KAN-17.

**A slip caught before showing me:** it first wrote "renders 10 resources" when the render had 9.

## Chart fixes (KAN-16)

**Prompt:** asked Claude Code to start KAN-16.

**Decisions I made:**
- **Bake the `data/` sample into the image** rather than keep a download step. Before choosing, I asked what the original chart's zip was: it's the real 15 GB Companies House file, not test data.
- **One existing Secret for credentials,** never in values.
- **Fix all the medium and low findings.**
- **Postgres 17.** I asked whether 13 came from the brief; it didn't (it was the subchart's default).

**Checked before designing, rather than assumed:**
- The subchart's real value keys and init script: the user owns the database, so it can create tables on Postgres 15+.
- The pipeline's peak memory on the sample: 470 MB, which sets the requests and limits.
- That libpq fills `PGUSER`/`PGPASSWORD`/`PGDATABASE` into a credential-free URL.

**AI output corrected:**
- **A checksum annotation:** Claude added a `checksum/config` pod annotation, a Deployment pattern that does nothing for a CronJob, with a misleading comment. It spotted this itself when reviewing the render and removed it.
- **A broken table:** a scripted edit merged two cells in every `REVIEW.md` row (`||`). It was caught by a cell-count check.

**How it was checked:**
- `helm lint --strict`.
- `helm template`, reviewed by hand.
- Edge-case renders: a release named `my-postgres`, Postgres disabled with and without `database.host`, no Secret name, and `dryRun: true`.

**Not yet confirmed:** nothing has run on a cluster. That's KAN-17.

## Dockerfile and kind deploy (KAN-17)

**Prompt:** asked Claude Code to start KAN-17 once Docker (Colima), kind and kubectl were installed.

**What it produced:**
- **`Dockerfile`:** two stages (build the wheel, then a slim runtime). It runs as UID 10001 to match the chart, bakes in the `data/` sample, and uses the `python -m psc_pipeline` entrypoint. psycopg's `binary` extra bundles libpq, which the slim image lacks; locally it uses Homebrew's libpq.
- **`scripts/kind-deploy.sh`:** a repeatable deploy. It creates the cluster, builds and loads the image, creates the Secret with passwords generated at runtime (never written to disk), runs `helm upgrade --install`, starts the job now rather than waiting for Friday, streams its logs and runs `helm test`.

**Checked before the cluster:** the image was run under the chart's restrictions (`--read-only`, non-root, all capabilities dropped, no new privileges). It produced the same 29,125 records and an "ok" data-quality status as the local run.

**What deploying on kind found:** `helm lint` and `helm template` passed, but two problems introduced by the KAN-16 fixes only showed up on a real cluster:
1. **`helm install --wait` hung.** The new output volume uses `WaitForFirstConsumer` storage and doesn't bind until the first job runs. Fixed by installing without `--wait` and waiting on the Postgres rollout instead.
2. **The job sat in `Init:0/1`.** As non-root UID 10001, `pg_isready` had no user name and gave up ("no attempt"). This was diagnosed by reproducing it in a local container (`local user with ID 10001 does not exist`) before changing anything. Fixed with `-U postgres`.

Both are recorded in `REVIEW.md` as problems the fixes introduced, not hidden.

**A misleading exit code:** the background run reported exit code 0 while the job hadn't finished, because the script's output was piped through `grep`. Claude didn't take the exit code at face value and checked the cluster.

**Confirmed on the cluster:**
- A real lookup uses the primary-key index.
- `helm test` passes.
- There are no RBAC bindings and no service-account token, and the pod is non-root and read-only.
- The data survives a Postgres pod restart.
- The output files persist.
- A missing Secret stops the install with a clear message.

## README "Running the solution" (KAN-18)

**Prompt:** asked Claude Code to start KAN-18.

**What it produced:** the README section, with exact commands for each part:
- install, run, and look up a company with `jq` and with Postgres
- run the tests
- deploy on kind with one script, then look up a company in the cluster
- a collapsed by-hand deploy for other clusters

**How it was checked:** Claude followed the README verbatim in a **fresh clone** with a **new venv**, then on a **brand-new kind cluster** (deleted and recreated). The only change was a throwaway database name, so the dev database wasn't touched.

**Error caught:** the README said "115 tests". A fresh clone without Postgres gives 114 passed + 5 skipped (119 in total).

## NOTES.md and final checks (KAN-19, KAN-20)

**NOTES.md:** written by me. During each ticket Claude suggested points for it in chat only (`CLAUDE.md` forbids it from writing the file). When I'd written it, I asked Claude to **check it for accuracy** against the code, the data-quality report, `REVIEW.md` and this log. It edited nothing and listed what was wrong, which I fixed myself:
- **One claim was wrong:** I'd written that `helm lint` highlighted the chart's blocking problems. It passed and caught none of them; they were found by reading the rendered templates.
- **Imprecise:** "no depth cap" (there is a safety cap of 50, not a depth limit), "over 20 responses" (exactly 20), the mutation checks (five were run, not two), and a hand trace described as one chain when there were two traces (a chain and a cycle).
- To check "115 tests had missed it", Claude ran the tests at the commit before the fix: 115 (110 passed, 5 skipped), so that one stood.

**Secrets check (KAN-20):** every file and every commit on the branch since upstream `main` was searched for passwords, tokens, keys and personal details:
- The only password strings are the original chart's, quoted in `REVIEW.md` finding #8 to show why they had to go.
- `values.yaml` holds only Secret key names, the README uses placeholders, and `scripts/kind-deploy.sh` generates passwords at run time without writing them to disk.

**Final state:** 119 tests pass with Postgres; `ruff check`, `ruff format --check` and `helm lint --strict` are clean.
