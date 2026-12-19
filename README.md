# Persons with Significant Control

A sample of the Companies House Persons with Significant Control (PSC) snapshot, and a Helm chart to run a pipeline over it on Kubernetes.

This repository is the starting point for a technical exercise. **Your task is described in [`TASK.md`](TASK.md).** This README covers what's here and what you need.

## Requirements

- Python 3.11 or later, and the SQL engine of your choice if you want one
- Docker
- Helm 3
- Optional: a local Kubernetes cluster such as [kind](https://kind.sigs.k8s.io/), k3d or minikube, and kubectl, to check your chart

## How it's laid out

```
data/
  persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz   The raw sample: gzip, JSON lines
  README.md                                                             Where the data comes from, and its licence
kubernetes/helm/
  psc-pipeline/                                                         The chart for Part 2 of the task
artifacts/                                                              You fill this in: plans, prompts, session logs
NOTES.md                                                                You fill this in: your notes
REVIEW.md                                                               You fill this in: your review of the chart
TASK.md                                                                 The task
```

There is no starter code for the pipeline. Choose your own tools and layout.

### The data

The sample holds about 48,000 records for about 29,000 companies, in the format Companies House publishes the full snapshot. Each line is one JSON record. See [`data/README.md`](data/README.md).

### The chart

`kubernetes/helm/psc-pipeline/` is an umbrella chart: a weekly CronJob for the pipeline, and PostgreSQL from the [groundhog2k `postgres` chart](https://github.com/groundhog2k/helm-charts/tree/master/charts/postgres) as a dependency. Part 2 of the task is about this chart.

## Running the solution

Run from the repository root. Python 3.11+ is enough for the tests and a complete dry run.

```sh
python3 -m unittest -v
python3 -m psc_pipeline --check
```

### Local PostgreSQL

With Docker running, use a fresh disposable database on localhost. The pipeline replaces **all rows** in the target `psc` table. A failed transaction leaves the previous snapshot intact.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export PGHOST=127.0.0.1 PGPORT=55432 PGUSER=postgres PGDATABASE=psc
export PGPASSWORD="$(openssl rand -hex 24)"
docker run -d --rm --name psc-local -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=psc -e POSTGRES_PASSWORD="$PGPASSWORD" postgres:16.10
until docker exec psc-local pg_isready -h 127.0.0.1 -U postgres -d psc; do sleep 1; done
.venv/bin/python -m psc_pipeline
docker exec psc-local psql -U postgres -d psc -c "SELECT response FROM psc WHERE company_number = '13985873'"
docker stop psc-local
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD
```

### Kubernetes

Use Docker, kind, kubectl, Helm 3.19 and OpenSSL. This creates a fresh local cluster (Kubernetes 1.27+ with a default StorageClass). For another cluster, push the built image to an accessible registry and override `image.repository` and `image.tag`. Create the Secrets once per fresh database.

```sh
chart=kubernetes/helm/psc-pipeline
helm repo add groundhog2k https://groundhog2k.github.io/helm-charts/
helm dependency build "$chart" --skip-refresh
helm lint "$chart"
docker build -t psc-pipeline:0.2.0 .
kind create cluster --name psc-verify --image kindest/node:v1.34.0
kind load docker-image --name psc-verify psc-pipeline:0.2.0
kubectl create namespace exercise
kubectl -n exercise create secret generic psc-admin --from-literal=password="$(openssl rand -hex 24)"
kubectl -n exercise create secret generic psc-writer --from-literal=username=writer --from-literal=database=psc --from-literal=password="$(openssl rand -hex 24)"
helm install check "$chart" -n exercise --wait --timeout 2m &&
kubectl -n exercise create job --from=cronjob/check-psc-pipeline first &&
kubectl -n exercise wait --for=condition=complete job/first --timeout=90s &&
kubectl -n exercise logs job/first
kubectl -n exercise exec check-postgres-0 -c postgres -- psql -U writer -d psc \
  -c "SELECT response FROM psc WHERE company_number = '13985873'"
```

Expect one person at each of levels 0, 1 and 2. The CronJob repeats at 00:00 UTC on Fridays. Delete the disposable cluster afterwards with `kind delete cluster --name psc-verify`.

### Reading the result

For the example above, `company_number` is `13985873` throughout the response. Each person's `registered_company_number` identifies the company on their filing. At levels 0, 1 and 2 these are `13985873`, `08657440` and `17221316` respectively. Both fields are strings to preserve prefixes and leading zeros.

- The primary key is a text company number. The JSONB response contains the snapshot date, nonempty levels and warnings inherited from reachable companies. An empty levels object means no matching registrations were found. An unknown company returns no row.
- `is_complete` means no known gaps in the parsed records for this company or its ownership chain. An unresolved statement such as `statement:psc-exists-but-not-identified` makes it false. Known people remain visible. Expired and future statements have no effect.
- `declared_no_controllers` is true only for an uncontradicted, active declaration by the requested company. An empty result alone cannot establish that. A conflicting declaration triggers a warning. A corporate controller's own declaration applies only to that controller.
- Include active, named individual PSCs and individual beneficial owners. Each result carries the original Companies House `kind` in `type`, plus the name and registration link. Protected and legal persons are excluded. Dates use the footer day, with cessation effective that day.
- Follow corporate PSCs and corporate beneficial owners by UK registration number, never by name. For corporate beneficial owners with no country, accept an explicit UK register name from a small allowlist. Country labels use case, whitespace and ampersand normalization, then an exact match against `UK_COUNTRY_LABELS` (including `U.K.`, `GB-ENG` and `GB-NIR`). An explicit country takes precedence over the register name. Foreign, misspelled or ambiguous labels with usable numbers produce `foreign_or_uncertain_register` and mark the response incomplete. To review affected companies, run `SELECT company_number FROM psc WHERE response->'warnings' ? 'foreign_or_uncertain_register';` This includes inherited warnings.
- For short corporate numbers with a [verified prefix](https://assets.publishing.service.gov.uk/media/5d08c0f340f0b6094a379078/uniformResourceIdentifiersCustomerGuide.pdf#page=7) (`SC`, `SL`, `NI`, `ZC`), keep the letters and left-pad the digits to six. Count these formatting changes even when the target is missing. Follow only UK links found in this snapshot. Never infer a missing number from a name.
- Return each registration once per reachable level. For example, a direct corporate controller also reachable through another company can contribute the same registration at levels 1 and 2. Distinct registrations stay separate even for identical names. Stop a route before it repeats a company. The log counts these skipped steps across all routes. Exploring every such path can become expensive in densely connected graphs.
- Inspect stdout for malformed line numbers, footer reconciliation, normalization counts, exclusions and unresolved links. Missing totals, conflicting links, inconsistent IDs or unexplained count differences stop publication. For a reconciled snapshot, finish the report and block publication if unreadable lines exceed either 0.1% of the source footer total or 100 records. Override with environment variables `PSC_MAX_MALFORMED_PERCENT` and `PSC_MAX_MALFORMED` respectively. A damaged line contributes no personal details. When its company number and self link agree, the company and its dependants get a `malformed_source_record` warning. Otherwise the log counts it as `malformed_unassigned` and no company is guessed. The original file and line number allow investigation.

For malformed lines, the job logs a JSON `psc_source_damage` event. A warning allows publication. An error blocks the write and the process exits unsuccessfully. The previous dataset stays available. To notify the data team, route error events through the deployment’s monitoring service and group retries by source and snapshot date. No external notification service is configured here.
