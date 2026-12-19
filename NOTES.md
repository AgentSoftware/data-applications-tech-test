# Notes

<!-- One page at most, about 500 words. Write this yourself, not with AI. Keep the six headings. See "What to hand back" in TASK.md. -->

## What I built

I have built a python pipeline that takes Companies House PSC snapshot and delivers who controls a company, directly or indirectly.

It validates and deduplicates the data, then stores the precomputed results as JSONB in PostgreSQL so the API only needs one lookup. I also keep the execution history in PostgreSQL so I can check what happened on each run. It is dockerised and scheduled weekly on k8s using Helm.

## Decisions

- **Python** – Simple and easy to maintain
- **Breadth-first search** – BFS make sense when going level by level for following ownership chains
- **Identity** – two people can have the same name, so I had to use registration references to remove duplicates within each level
- **Beneficial owners** – included individual PSCs and individual beneficial owners because both help identify the people behind a company
- **Data quality** – in my opinion DEs at first should fix formatting issues that could be verified. I didn't want to guess missing information. The pipeline returns known people with warnings and completeness indicators.
- **PostgreSQL** – No point recalculating ownership for every API request.We can precompute everything and replace the dataset in one transaction.
- **Snapshot dates** – I reject older snapshots so they don't overwrite newer data. I allow same-date reruns in case I need to retry a failed run or reload a corrected file.

## How I checked it

I reviewed the data profiling and checked the counts against the snapshot totals. Found 476 duplicates and 3 malformed records.

Then, codex traced ownership chains against the source and ran 29 automated tests. I reviewed the results, including two deliberate changes to the logic that the original tests missed. The updated tests caught both.

Codex ran Helm, deployed locally on k8s and compared all 29,127 database responses with the Python output. It also tested reruns, stale record removal and transaction rollback.

## How I worked

I started with the requirements and the data, using Codex for investigation, implementation, testing and infrastructure review.

Codex initially recommended to keep only the shortest ownership path. I however suggested that because if two routes lead to the same registration at levels 1 and 2, we can lose level 2 which may be useful for end user. I prefer discuss that with end users. For this exercise I kept each registration once per applicable level.

## Production

For prod I would keep immutable weekly snapshots and metadata in GCS. Once a file lands, Dataflow processes it in parallel after splitting it where needed. BigQuery would handle transformations, deduplication and rejection tracking.

We will need to benchmark recursive SQL against Python on GKE for correctness, performance and cost. Then publish validated results to a new Elasticsearch index, switch the alias and keep the previous index for rollback.

Also, automate testing and versioned deployments, monitor late files, freshness, counts and failures, and send severity-based alerts and recovery notifications.

## What I'd do next

Next would be to benchmark all 16 million records, tracking memory to see how it behaves when ownership paths multiply. We also need to agree on quality thresholds and freshness SLAs with stakeholders and estimate infrastructure costs.
