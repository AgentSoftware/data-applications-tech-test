# Plan: PSC tech test (first draft)

> This is the first, 18-task draft (about 7h 50m). It was cut to 13 tasks (about 4h 30m) to fit the brief's 3–4h budget, and the cut version is the one in Jira: epics KAN-4 to KAN-7, tasks KAN-8 to KAN-20. See `../prompts.md` for why. This file is kept as it was, to show the planning history.

Jira-ready plan. Import `jira-import.csv` (Jira → Settings → System → External system import → CSV; map **Issue Id**/**Parent Id** for the epic hierarchy and **Original Estimate** in seconds). Total estimate: **7h 50m** against a 3-4h budget, so T11, T14 and the optional items are the ones to trim first.

Order of work: E1 → T3/T4 → T12 (review **before** changing the chart) → T5-T10 → T11, T13-T15 → E4.

## E1: Setup and AI workflow

Get the repo ready and set up how Claude Code is directed and checked, so the AI work is visible in artifacts/.

### T1: Fork the repo, create a work branch, and add the Python project skeleton _(~15m)_

Fork the repo and branch from main (e.g. feat/psc-pipeline). Add pyproject.toml (Python 3.11+), a src/psc_pipeline package, tests/, ruff and pytest. Make sure .gitignore covers outputs and venvs.

AC: `pytest` runs (even with zero tests); `python -m psc_pipeline --help` works.

### T2: Write CLAUDE.md and a plan/prompt log in artifacts/ _(~20m)_

Write a CLAUDE.md for the repo: scope (build only what TASK.md asks for), stack, conventions, a rule that the input file is never modified, a rule to test before claiming done, and a ban on secrets. Save this plan, your key prompts, and notes on where you rejected or corrected AI output to artifacts/.

AC: artifacts/ shows the plan, the prompts and the corrections. No secrets.

## E2: Part 1: PSC pipeline

Turn the raw snapshot into a per-company dataset that answers GET /companies/{company_number}/persons-with-significant-control with one lookup, grouped by control level, current PSCs only. Report data quality as part of the pipeline.

### T3: Profile the raw snapshot and record the findings _(~25m)_

Explore the input before writing any transforms, and write the findings to artifacts/data-profile.md.

Initial findings (verify these):
- 48,154 lines, about 29.6k companies.
- 3 lines are not valid JSON.
- 1 'totals#persons-of-significant-control-snapshot' trailer line has no company_number.
- Kinds: individual 33,099; corporate-entity 11,803; statement 2,976; legal-person 106; individual-beneficial-owner 65; corporate-entity-beneficial-owner 47; super-secure 38; exemptions 16.
- About 11.8k records have ceased_on set, so they are not current.
- Corporate PSC identification.registration_number is missing on 416 records, and the casing and padding vary (e.g. 'Oc360196'). About half do not match a company in the file as written.

AC: the profile covers counts by kind, ceased vs active, the fields with nulls, and the registration_number formats.

### T4: Decide the domain rules and write them up as a short spec _(~20m)_

Make each call and say why, in artifacts/spec.md:
- What counts as a 'person': individual, super-secure (redacted), legal-person, beneficial owners?
- Statements and exemptions: keep them as metadata, not as persons?
- 'Now' means no ceased_on (and not ceased=true).
- How to match a corporate PSC to a company number: normalise registration_number (uppercase, strip, zero-pad numeric numbers to 8) and only treat UK/Companies House registrations as followable.
- Unfollowable chains (foreign entity, missing reg number, company not in the snapshot): flag them in the output and the report, don't drop them silently.
- Cycles (A→B→A) and a maximum depth.
- Dedupe a person who reaches the company through several paths: keep the lowest level and record the path.
- Output shape: one row/doc per company_number holding levels[] → persons[], plus unresolved[] and the path (via company numbers).

AC: the spec is signed off by you and referenced from CLAUDE.md.

### T5: Ingest: stream and parse the JSON lines, with validation and quarantine _(~30m)_

Stream the gzip file without changing it. Validate each record against a minimal schema (company_number present and in the right format, data.kind known, the required fields for each kind). Send bad records to a quarantine output with a reason code. Never fail silently.

AC: the 3 malformed lines and the totals trailer show up in quarantine with reasons. Unit tests cover each reason.

### T6: Normalise: current PSCs, people vs corporate PSCs, and company-number matching _(~30m)_

Filter to current PSCs. Split the records into 'persons' and 'corporate edges' (child company → parent company number). Normalise registration numbers, and keep the raw value for audit.

AC: tests cover the ceased filter, the normalisation edge cases (OC/SC/NI prefixes, padding, whitespace, foreign) and kind classification.

### T7: Resolve ownership chains into levels (graph walk with cycle and depth guards) _(~45m)_

For every company, walk the corporate edges upward with a BFS. Level n holds the persons of the companies n hops up. Handle cycles, diamonds (a person reachable through several paths: keep the minimum level) and a maximum depth. Record the unresolved edges with a reason.

AC: tests on synthetic fixtures: the ZZ000001→ZZ000002→ZZ000003 example from TASK.md, a cycle, a diamond, a foreign corporate PSC, a missing reg number, and a company with only statements.

### T8: Write the serving output (one lookup per company) and load it to Postgres _(~30m)_

Write the output as a single table keyed by company_number with a JSONB payload, or as JSONL/Parquet locally. Make the load idempotent (load into a staging table, then swap or replace in one transaction) so readers never see a half-written table. Support a local file sink for running without a DB.

AC: `SELECT payload FROM company_psc WHERE company_number = '...'` returns the full grouped answer.

### T9: Data quality report and run summary _(~25m)_

Each run writes a machine-readable DQ report (JSON) and logs a summary: records read, quarantined by reason, ceased filtered, persons by kind, edges followed vs unresolved by reason, cycles found, maximum depth. Set thresholds that fail the run, e.g. a quarantine rate above X% or a row count that differs from the totals trailer.

AC: the report is produced on the sample and its numbers reconcile with T3. A threshold breach gives a non-zero exit.

### T10: End-to-end test, plus a manual check of AI-generated logic against hand-traced companies _(~25m)_

Add an integration test that runs the CLI on a small fixture file. Pick 3 real multi-level companies from the sample, trace them by hand with grep/jq, and compare against the pipeline output. Write up what you checked in artifacts/.

AC: the e2e test passes, and the hand-traced results match (or the differences are explained).

### T11: Dockerfile for the pipeline _(~15m)_

Use a slim Python base, run as non-root, and include the sample data or mount it. ENTRYPOINT is python -m psc_pipeline. Configure it with env vars (DATABASE_URL, INPUT_PATH, LOG_LEVEL, DRY_RUN).

AC: `docker run` against a local Postgres produces the output table.

## E3: Part 2: Helm chart review and fix

Review the chart as received (before changing it) in REVIEW.md, then fix it so it installs and runs the pipeline on a local kind cluster.

### T12: Review the chart as received and write REVIEW.md (before any changes) _(~35m)_

Run `helm dependency build`, `helm lint` and `helm template` on the untouched chart and record what fails. Rate each problem's severity.

Candidate issues to verify yourself:
- ClusterRoleBinding to cluster-admin.
- privileged: true and runAsUser: 0.
- Plaintext DB passwords in values and in a ConfigMap (DATABASE_URL); they should be in a Secret.
- ConfigMap namespace hardcoded to 'default'.
- DB host hardcoded to 'postgres', but the service name depends on the release.
- PSC_DRY_RUN given as an unquoted bool, so it fails to render or apply.
- The postgres values keys may not match the groundhog2k chart schema (check its values.yaml).
- The download initContainer fetches a dated, possibly nonexistent zip, and the --input path does not match what unzip produces. The brief says the input is the file in data/.
- busybox:latest; image tag latest with pullPolicy Always, which breaks images loaded into kind.
- backoffLimit 10 + restartPolicy OnFailure + concurrencyPolicy Allow lets runs overlap and retry a lot.
- Postgres persistence is off, so the results are lost whenever the pod restarts (this contradicts 'store the results').
- A 50Gi RWO PVC.
- Unused service, ingress, autoscaling and replicaCount values.
- test-connection hits a Service that does not exist.
- No resource requests or limits.
- appVersion 'latest'.
- No startingDeadlineSeconds or activeDeadlineSeconds.

AC: commit REVIEW.md on its own, BEFORE the fix commits, so the order is visible in git history.

### T13: Fix the chart's security and correctness problems _(~40m)_

Remove the cluster-admin binding (the pipeline doesn't need API access). Add a non-root securityContext. Move credentials into a Secret (generated or existingSecret). Use .Release.Namespace. Derive the DB host from the release name. Quote the env values. Align the postgres values with the groundhog2k schema. Pin image tags. Set concurrencyPolicy Forbid and a sensible backoffLimit. Turn on Postgres persistence. Remove the unused templates and values, or fix the helm test so it checks the DB.

AC: `helm lint` is clean, and `helm template` output reviewed by hand.

### T14: Wire the chart to run this pipeline's image and input _(~25m)_

Make the command, args and env match the pipeline CLI. Decide how the input gets in: bake the sample into the image (simplest and reproducible for the test), or keep a download initContainer behind a value. Document the choice in REVIEW.md.

AC: the values are the ones you actually use; no unused values are left.

### T15: Deploy and verify on a local kind cluster _(~30m)_

Steps: kind create cluster → docker build → kind load docker-image → helm dependency build → helm install → kubectl create job --from=cronjob/<name> manual-run → check the logs → psql query for one company.

AC: the job completes, the output table is populated, the lookup returns the expected levels, and the commands are captured for the README.

## E4: Write-up and hand-back

Documentation and PR. NOTES.md must be written by you, not by AI.

### T16: README 'Running the solution': exact commands from a clean clone _(~15m)_

Cover running the pipeline locally, the tests, docker, the kind + helm deploy, and looking up one company.

AC: follow the commands in a fresh clone and they work.

### T17: NOTES.md (write it yourself, 500 words max, keep the six headings) _(~30m)_

Six headings: What I built, Decisions, How I checked it, How I worked, Production, What I'd do next.

For Production, cover GCS landing → Dataflow/BigQuery transform (a recursive CTE or iterative joins in BQ) → export to Elasticsearch (one doc per company) with an alias swap; Cloud Composer or a scheduled trigger; DQ metrics to Cloud Monitoring with alerts on thresholds and row-count deltas; and partitioning by snapshot date.

Also cover the optional items in one sentence each: serve it, the reverse lookup, and next week's snapshot (full rebuild with atomic swap vs diff by etag).

AC: written by you, without AI.

### T18: Clean up artifacts/, check for secrets, open the PR against upstream main _(~15m)_

Check artifacts/ for secrets (grep for passwords and tokens). Make sure the chart doesn't ship real credentials. Open a PR from your branch to upstream main and send the link.

AC: the PR is open and the link is sent.
