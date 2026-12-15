# Notes

## What I built
I built a weekly pipeline that writes a data-quality report and quarantine file. Reconciled against the snapshot 44,723 PSCs were accepted with 3 quarantined lost/unexpected records.
Options are set by CLI flag or environment variable. Image runs locally and in a Helm CronJob. Failed stages exit with an error failing loudly.

## Decisions
I made decisions based on the TASK.md, weighing Claude’s recommendations on this basis. 
Each PSC appears once, at the closest level, with per-company "via" list removing the need for API consumers to deduplicate.
I used a composite forename + surname + birth month/year key as there was no uniform ID key. For consistency I ignored titles, matching middle names when missing on one side. The trade off is that PSCs with matching credentials would be merged.
Duplicates can be safely dropped. PSCs registered twice at the same company are merged. Disagreeing copies are quarantined.
PSCs are retrieved breadth-first with each company once, depth cap of 50. Served with one row per company number. Each run builds a table per transaction. Failed runs preserve data so empty output can't overwrite table.
Credentials to be stored as Secrets with no passwords committed elsewhere.

## How I checked it
- Reconciliation: every PSC output or quarantined with explanation.
- Implementations of profiling script and pipeline tests give identical counts.
- Mutation testing: 
    - foreign-registration check
    - control-nature merge
    - cycle flagging
    - lowest-level dedupe
    - strict middle names 
- Hand trace: Manual run with jq commands to three-level chain and cycle to avoid AI checking itself.
- End to end: CLI runs as subprocess covering data-quality through to Postgres.
- Chart: Helm lint passed, catching no bugs. These were surfaced in rendered templates. Kind deployment found additional bugs. Security fixes applied to cluster, data survives Postgres restart, missing Secret stops the install.
   - README: Commands tested in a fresh clone and a new kind cluster.

## How I worked
- Claude planned the work from TASK.md in Jira. I cut this from 7h 50m to fit the 3-4h target, prioritising the brief.
- CLAUDE.md contains rules - data/ is read-only, chart review is committed before chart changes, tests run first.
- Hand Trace checked output raising a bug that 115 tests had missed: the same person listed twice in 20 responses when one record omits middle name.
- Questioning data:  476 duplicates surfaced 44 same-person, same-company pairs with different control natures. The spec silently picked one of each pair. Running on real output found the title problem, which the unit tests missed.

## Production
- External Secrets backed by GCP Secret Manager and IAM credentials.
- CI: build the image, then run helm template + kubeconform, a kind install, a job run and helm test.
- Streaming or a distributed approach.


## What I'd do next
When using real weekly data:  
 - Alerting on success/breaches/weekly changes.
 - Store weekly files in GCS under a dated path, trigger processing from there. 
 - Use a managed database.
 - Streaming/distributed approach (Dataflow/BigQuery).
 - Query Companies House for consistent ID
 - API: normalise requested company number to match pipeline.
 - Thresholds flag but don't fail: This was scope cut for time.
  - Runs rebuild from full snapshot - diff weekly and alert on large changes.