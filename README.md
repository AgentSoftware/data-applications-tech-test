# Persons with Significant Control

This Python pipeline turns a Companies House snapshot into one PostgreSQL row per company. Each JSONB response groups people by control level, so the API can return the result with one indexed lookup.

```sql
SELECT response FROM psc WHERE company_number = '13985873';
```

The [pipeline](psc_pipeline.py) reads the [supplied gzip sample](data/README.md) unchanged. The [Helm chart](kubernetes/helm/psc-pipeline/) schedules a weekly run and deploys PostgreSQL using the groundhog2k chart.

[Exercise](TASK.md) · [Decisions](NOTES.md) · [Chart review](REVIEW.md) · [Tests](test_pipeline.py) · [Verification log](artifacts/checks.md)

## Running the solution

From the repository root, use Python 3.11+ to run the tests and process the full sample without writing to PostgreSQL. Both commands use only the standard library.

```sh
python3 -m unittest -v
python3 -m psc_pipeline --check
```

The sample produces 29,127 company responses. Three truncated lines generate warnings. Company `13985873` has one person at each of levels 0, 1 and 2, registered against `13985873`, `08657440` and `17221316` respectively.

### Local PostgreSQL

With Docker and OpenSSL available, run this block in a POSIX shell. It starts a disposable database on localhost, loads the sample, queries one company and removes the container on exit. The pipeline replaces **all rows** in the target `psc` table.

```sh
(
  set -e
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
  export PGHOST=127.0.0.1 PGPORT=55432 PGUSER=postgres PGDATABASE=psc
  export PGPASSWORD="$(openssl rand -hex 24)"
  db=$(docker run -d --rm -p 127.0.0.1:55432:5432 \
    -e POSTGRES_DB=psc -e POSTGRES_PASSWORD="$PGPASSWORD" postgres:16.10)
  trap 'docker stop "$db" >/dev/null' EXIT
  attempts=30
  until docker exec "$db" pg_isready -h 127.0.0.1 -U postgres -d psc; do
    attempts=$((attempts - 1))
    if [ "$attempts" -eq 0 ]; then
      echo "PostgreSQL did not start. Check the container logs below." >&2
      docker logs "$db"
      exit 1
    fi
    sleep 1
  done
  PSC_TEST_POSTGRES=1 .venv/bin/python -m unittest -v test_postgres
  .venv/bin/python -m psc_pipeline
  docker exec "$db" psql -U postgres -d psc -c "SELECT response FROM psc WHERE company_number = '13985873'"
)
```

### Kubernetes

Use Docker, kind, kubectl, Helm 3.19 and OpenSSL. Run these commands together in a shell. The example creates a local cluster with a default StorageClass. On another cluster, use Kubernetes 1.27+ and push the image to a reachable registry, overriding `image.repository` and `image.tag`. Create the two Secrets only for a fresh database.

```sh
(
  set -e
  chart=kubernetes/helm/psc-pipeline
  helm repo add groundhog2k https://groundhog2k.github.io/helm-charts/
  helm dependency build "$chart" --skip-refresh
  helm lint "$chart"
  docker build -t psc-pipeline:0.2.2 .
  kind create cluster --name psc-verify --image kindest/node:v1.34.0
  kind load docker-image --name psc-verify psc-pipeline:0.2.2
  kubectl create namespace exercise
  kubectl -n exercise create secret generic psc-admin --from-literal=password="$(openssl rand -hex 24)"
  kubectl -n exercise create secret generic psc-writer --from-literal=username=writer --from-literal=database=psc --from-literal=password="$(openssl rand -hex 24)"
  helm install check "$chart" -n exercise --wait --timeout 2m
  kubectl -n exercise create job --from=cronjob/check-psc-pipeline first
  kubectl -n exercise wait --for=condition=complete job/first --timeout=90s
  kubectl -n exercise logs job/first
  kubectl -n exercise exec check-postgres-0 -c postgres -- psql -U writer -d psc \
    -c "SELECT response FROM psc WHERE company_number = '13985873'"
)
```

The CronJob runs at 00:00 UTC on Fridays. Delete the disposable cluster with `kind delete cluster --name psc-verify`.

## Next week's snapshot

Use a **full** gzip JSON Lines snapshot with the same footer format. Keep each original file unchanged. The footer date determines which registrations are current. With the virtual environment installed and the `PG*` connection variables pointing at the intended database, run:

```sh
.venv/bin/python -m psc_pipeline --input /path/to/next-week.txt.gz --check
.venv/bin/python -m psc_pipeline --input /path/to/next-week.txt.gz
```

Rebuilding the graph picks up indirect changes too. If a parent company's controller changes, every affected company's response is recalculated. A company missing entirely from the new file loses its row. A company with only ceased registrations keeps its row with empty levels. The database lock serialises writers, and the delete and bulk load commit together. Failed validation or a failed write leaves the previous snapshot in place.

The sample CronJob reuses the bundled file. To run another snapshot on Kubernetes, mount it and pass `--input` with its path, or build a new image with a new tag. There is no automatic download. Under the writer lock, publication rejects a footer date older than the last successful snapshot. The first upgrade checks existing responses if there is no run history. Same-date replacements are allowed for retries and corrections. `--check` runs offline and skips this database comparison.

## Run history

Each database load records a row in `pipeline_runs`. The success update commits with the data. A failed load records the stage and exception type after rollback. Counts may be partial and the date stays null if reading failed. A disconnected or killed job can leave a run marked `running`. If PostgreSQL is unavailable at startup, check the job logs.

```sql
SELECT run_id, snapshot_date, status, started_at, finished_at - started_at AS duration,
       counts, published_rows, failure
FROM pipeline_runs ORDER BY run_id DESC LIMIT 10;
```

The optional [PostgreSQL tests](test_postgres.py) run in separate temporary schemas in the disposable database above. They are skipped by default.

## Reading the result

- `company_number` identifies the requested company. Each person carries their name, original Companies House `type`, registration link and `registered_company_number`. Both numbers are strings so prefixes and leading zeros survive.
- Level 0 holds direct registrations. Each corporate link adds one level. Return a registration once per reachable level. Different links with identical names remain separate. Stop a route before it repeats a company. A branch trapped in a loop with no known outcome raises `unresolved_ownership_chain`, even when another branch has named people. Exploring every route can be expensive on dense graphs.
- `is_complete` means no known gaps in the parsed ownership chain. Warnings propagate to dependent companies. An empty `levels` object means no matching people were found. Only an active, uncontradicted declaration by the requested company sets `declared_no_controllers`. Unknown companies return no row.

## Data checks

- Include active individual PSCs and individual beneficial owners. Exclude protected and legal persons. Cessation takes effect on the snapshot day. Unresolved statements and conflicting declarations generate warnings.
- Follow corporate PSCs and corporate beneficial owners using a UK registration number present in the snapshot. Match country labels against an explicit list after normalising case, whitespace and ampersands. For corporate beneficial owners missing a country, accept a small list of UK register names. Never join by company name.
- Left-pad numeric identifiers to eight digits. For [verified prefixes](https://assets.publishing.service.gov.uk/media/5d08c0f340f0b6094a379078/uniformResourceIdentifiersCustomerGuide.pdf#page=7) (`SC`, `SL`, `NI`, `ZC`), pad the digits to six. The logs count formatting changes even if the target is missing.
- Reject malformed JSON lines and log the line number and reason. Matching company and registration identifiers allow a warning without using any damaged personal details. Otherwise the line counts as `malformed_unassigned`. The original file and line number allow investigation.
- Missing totals, conflicting registrations, inconsistent source identifiers or unexplained count differences block publication. For reconciled data, the default limits are 100 malformed records and 0.1% of the footer total. Exceeding either blocks the update. Override with `PSC_MAX_MALFORMED` and `PSC_MAX_MALFORMED_PERCENT`.
- The JSON `psc_source_damage` event distinguishes a warning from a blocked update. External notifications require a monitoring service. To find companies affected by foreign or uncertain registrations, including inherited warnings, run:

```sql
SELECT company_number FROM psc WHERE response->'warnings' ? 'foreign_or_uncertain_register';
```
