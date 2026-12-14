# Notes

## What I built

- A weekly pipeline writes a data-quality report and a quarantine file, reconciled against the snapshot: 44,723 accepted + 3 quarantined PSCs for lost/unexpected records.
- Options set by CLI flag or environment variable. Image runs locally and in Helm CronJob. Unwritten stages exit with an error rather than failing silently.



## Decisions

- Output shape: Each person appears once, at the closest level, with per-company "via" list removes need for API consumers to deduplicate.
- Identity key: Matched on forename + surname + birth month/year ignoring titles due to inconsistency. Middle names must match or be missing on one side. This mitigates inconsistencies in the notifications link and the snapshot having no reliable person ID. Limitation: different people with the same name and birth month would be merged.
- Duplicates and conflicts: Duplicates can be safely dropped. PSCs registered twice at the same company are merged. Disagreeing copies are quarantined.
- Graph walk: Breadth-first, each company once, no depth cap.  Answers with no PSC are explained.
- Serving: One row per company number. Lookups on primary-key read. Each run builds a new table per transaction. Failed runs preserve previous data, empty output can't overwrite table.
- Thresholds flag a run but don't fail: This was a scope cut for time.
- Chart: Credentials stored as Secrets. No passwords elsewhere.


## How I checked it

- Reconciliation: every PSC output or quarantined with explanation.
- Two independent implementations: profiling script and pipeline tests give identical counts.
- Mutation testing: for foreign-registration check and control-nature merge.
- Hand trace: Manual run with jq commands to three-level chain to avoid AI checking itself.
- End to end: CLI runs as subprocess covering data-quality through to Postgres.
- Chart: Helm lint highlighted blocking problems. Helm template and resource checked against the subchart. Kind deployment found additional bugs. Security fixes applied to cluster, Data survives Postgres restart, missing Secret stops the install.
- README: Commands tested in a fresh clone and a new kind cluster.


## How I worked

- Claude planned the work from TASK.md in Jira. I cut this from 7h 50m against the 3-4h target, prioritising the brief in the changes.
- CLAUDE.md: data/ is read-only, chart review is committed before chart changes, tests run first.
- Hand Trace used to check output raising a bug that 115 tests had missed: the same person listed twice in over 20 responses when one record left out a middle name. Fixed with a regression test. 
- Questioning data: 476 initial duplicates surfaced 44 same-person, same-company pairs with different control natures. The spec silently picked one of each pair. Running on real output found the title problem, which the unit tests missed because they used names without titles. 



## Production

- Credentials: use External Secrets backed by Secret Manager, or better, Cloud SQL with Workload Identity and IAM sign-in so there's no password. Encrypt Secrets with Cloud KMS.
- CI: build the image, then run helm template + kubeconform, a kind install, a job run and helm test.


## What I'd do next

- Fail on breach: thresholds should block the table swap for real data.
- Alerting: on success/breaches/weekly changes.
- Storage: download, check and store weekly files in GCS under a dated path, then trigger processing from there. Use a managed database to avoid volume-binding.
- Scale: Streaming or a distributed approach (Dataflow or BigQuery). Serving via Elasticsearch with an alias swap.
- Identity: See if Companies House provides a reliable ID or score matches and review anomalies.
- API: normalise requested company number to match pipeline.
