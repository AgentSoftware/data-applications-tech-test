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
src/psc_pipeline/                                                       The pipeline (Part 1)
tests/                                                                  Unit, sample-reconciliation and end-to-end tests
scripts/                                                                Data profiler; kind deploy script
Dockerfile                                                              The pipeline image
```

There is no starter code for the pipeline. Choose your own tools and layout.

### The data

The sample holds about 48,000 records for about 29,000 companies, in the format Companies House publishes the full snapshot. Each line is one JSON record. See [`data/README.md`](data/README.md).

### The chart

`kubernetes/helm/psc-pipeline/` is an umbrella chart: a weekly CronJob for the pipeline, and PostgreSQL from the [groundhog2k `postgres` chart](https://github.com/groundhog2k/helm-charts/tree/master/charts/postgres) as a dependency. Part 2 of the task is about this chart.

## Running the solution

Commands run from the repository root of a fresh clone. The pipeline needs **Python 3.11+**. Loading Postgres locally also needs **libpq** (e.g. `brew install libpq`, or `pip install 'psycopg[binary]'`). Deploying needs **Docker** (or Colima), **kind**, **kubectl** and **Helm**.

### 1. Install

```sh
git clone https://github.com/elijaharley/data-applications-tech-test.git
cd data-applications-tech-test
git checkout feat/psc-pipeline          # until the PR is merged
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
```

### 2. Run the pipeline

```sh
python -m psc_pipeline                  # reads the sample in data/, writes output/ (about 3 s)
```

It writes three files to `output/`. The log ends with a data-quality summary (`data quality: ok | …`).

| File | What it is |
|---|---|
| `company_psc.jsonl` | One record per company (29,125): the endpoint's response, PSCs grouped by control level. Its shape is in [`artifacts/spec.md`](artifacts/spec.md). |
| `dq_report.json` | What the checks found: reconciliation against the snapshot's own totals, counts by reason, thresholds |
| `quarantine.jsonl` | Every rejected input line exactly as it arrived, with its line number and reason |

Options: `python -m psc_pipeline --help`. Every flag also has an environment variable (`INPUT_PATH`, `OUTPUT_DIR`, `DATABASE_URL`, `PSC_DRY_RUN`, `LOG_LEVEL`), which is how the Helm chart configures it.

### 3. Look up one company

```sh
jq 'select(.company_number == "09848973")' output/company_psc.jsonl
```

Or load Postgres (one table, `company_psc`, primary key `company_number`), so the API's request is **one indexed lookup**:

```sh
createdb psc_pipeline_dev
python -m psc_pipeline --database-url postgresql:///psc_pipeline_dev
psql -d psc_pipeline_dev -c "SELECT jsonb_pretty(payload) FROM company_psc WHERE company_number = '09848973'"
```

Company numbers are stored normalised (8 characters, uppercase, zero-padded), so the API should normalise the requested number the same way (`9848973` becomes `09848973`).

### 4. Run the tests

```sh
pytest                                   # 119 tests; the 5 Postgres tests are skipped
ruff check . && ruff format --check .
# include the Postgres tests (uses its own database):
createdb psc_pipeline_test
PSC_TEST_DATABASE_URL=postgresql:///psc_pipeline_test pytest
```

### 5. Deploy with the chart (kind)

```sh
scripts/kind-deploy.sh
```

The script:
1. creates a kind cluster called `psc`
2. builds the image (`Dockerfile`, with the `data/` sample baked in) and loads it into kind
3. creates the database Secret with generated passwords
4. installs the chart into namespace `psc`
5. starts a run now rather than waiting for Friday, and streams its logs
6. runs `helm test`, which checks the table is loaded

It's safe to run again.

Look up one company in the cluster's database:

```sh
kubectl -n psc exec psc-postgres-0 -c postgres -- sh -c \
  'psql -U "$USERDB_USER" -d "$POSTGRES_DB" -c "SELECT jsonb_pretty(payload) FROM company_psc WHERE company_number = '"'"'09848973'"'"'"'
```

Clean up: `scripts/kind-deploy.sh --delete` (and `colima stop` if you started Colima).

<details>
<summary>Deploying to another cluster by hand</summary>

```sh
docker build -t <registry>/psc-pipeline:0.1.0 . && docker push <registry>/psc-pipeline:0.1.0
kubectl create namespace psc
# The chart reads credentials only from this Secret. Use generated alphanumeric passwords
# (the Postgres subchart's init script can't handle a ' in a password).
kubectl -n psc create secret generic psc-pipeline-db \
  --from-literal=POSTGRES_PASSWORD=<superuser-password> \
  --from-literal=POSTGRES_DB=psc \
  --from-literal=USERDB_USER=psc \
  --from-literal=USERDB_PASSWORD=<pipeline-password>
helm repo add groundhog2k https://groundhog2k.github.io/helm-charts/
helm dependency build kubernetes/helm/psc-pipeline
# No --wait: the output volume only binds when the first job runs (WaitForFirstConsumer storage).
helm upgrade --install psc kubernetes/helm/psc-pipeline -n psc --set image.repository=<registry>/psc-pipeline
kubectl -n psc create job --from=cronjob/psc-psc-pipeline psc-first-run
kubectl -n psc logs -f job/psc-first-run -c pipeline
helm test psc -n psc --logs
```

The chart refuses to install if the Secret is missing. The values are documented in [`values.yaml`](kubernetes/helm/psc-pipeline/values.yaml), and what changed from the chart as received is in [`REVIEW.md`](REVIEW.md).

</details>

### Where to find the rest

| | |
|---|---|
| [`NOTES.md`](NOTES.md) | My notes: decisions, how I checked the work, production design |
| [`REVIEW.md`](REVIEW.md) | The chart review, what I changed, and what was confirmed on kind |
| [`artifacts/`](artifacts/) | The data profile, spec, plan, prompt log and hand trace |

---

Your task: **[`TASK.md`](TASK.md)**.
