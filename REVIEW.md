# Review: `kubernetes/helm/psc-pipeline`

This is a review of the chart **as received** (commits `7ad692a`, `ade5a41` and `3bd5dca`), written before any change to it, as I'd review a teammate's pull request. The **What I changed** column was filled in afterwards, with the fixes (KAN-16).

## Verdict: request changes

The chart lints cleanly, but it wouldn't work if installed. **Postgres never starts, the job waits for a host that doesn't exist, and the API server should reject the CronJob outright.** Separately, it gives the pipeline **full control of the cluster** (`cluster-admin` plus a privileged root container) and commits database passwords to git. Each of these is enough to block the merge on its own.

## How I reviewed it

I worked on a scratch copy, so the chart in the repo is untouched.

| Step | Result |
|---|---|
| `helm dependency build` | **Fails:** `no repository definition for https://groundhog2k.github.io/helm-charts/`. It needs a `helm repo add` that isn't documented. I pulled `postgres` 1.1.8 directly (`helm pull --repo …`) to carry on. |
| `helm lint` | Passes (one info: no icon). **Lint can't see any of the problems below:** they're about what the chart renders, not its syntax. |
| `helm template rel .` | Renders 9 resources (CronJob, ConfigMap, PVC, ServiceAccount, ClusterRoleBinding, test Pod, and the subchart's StatefulSet, Service and scripts ConfigMap). I checked each against the subchart's `values.yaml` and templates, and against what the pipeline actually reads (`src/psc_pipeline/cli.py`). |
| Cluster install | Not yet: there's no cluster or image until KAN-17. Findings marked *expected* follow from documented Kubernetes or Postgres image behaviour and will be confirmed on kind. |

**Severity:** 🔴 **Blocker:** install or run fails, or a serious security hole. 🟠 **High:** works, but wrong or unsafe in a way that will hurt. 🟡 **Medium:** a reliability or operability gap. ⚪ **Low:** cleanup.

## Findings

| # | Problem | Where | How much it matters | What I changed |
|---|---|---|---|---|
| 1 | **Postgres never starts.** Credentials are set under `postgres.auth.*`, but the groundhog2k chart has no `auth` key: it reads `settings.superuserPassword` and `userDatabase.{name,user,password}`. So the rendered StatefulSet gets **no `POSTGRES_PASSWORD`** (its only env var is `PGDATA`) and no Secret is rendered. The official `postgres` image refuses to initialise without a superuser password, and the `psc` user and database are never created. *Verified in render; refusal to start expected.* | `values.yaml:103-110` | 🔴 Blocker: no database, so nothing to load into | **Fixed.** Postgres values now use the subchart's real keys: `settings.existingSecret` for the superuser password, and `userDatabase.existingSecret` with `name`/`user`/`password` secret keys. The rendered StatefulSet now gets `POSTGRES_PASSWORD`, `POSTGRES_DB`, `USERDB_USER` and `USERDB_PASSWORD` from the Secret. |
| 2 | **Wrong database host.** `DATABASE_URL` and the `wait-for-postgres` init container both use `postgres`, but the subchart's Service is `<release>-postgres` (`rel-postgres` when rendered). The init container loops **forever**: it has no timeout, and the job has no `activeDeadlineSeconds`. So the pipeline never starts and the job never fails, and no alert fires. `NOTES.txt` uses the same wrong name. *Verified in render.* | `_helpers.tpl:68`, `cronjob.yaml:48`, `NOTES.txt:11` | 🔴 Blocker: hangs silently | **Fixed.** A helper derives the host exactly as the subchart names its Service (`<release>-postgres`, or `<release>` if that already contains "postgres"; checked by rendering both). `database.host` overrides it, and the install fails with a message if Postgres is disabled and no host is set. The wait now uses `pg_isready` and is bounded by the job's `activeDeadlineSeconds`. `NOTES.txt` was rewritten. |
| 3 | **`PSC_DRY_RUN` renders as a YAML boolean** (`value: false`). `EnvVar.value` must be a string, so the API server should reject the CronJob and `helm install` fails. *Rendered output verified; rejection expected.* | `cronjob.yaml:60` | 🔴 Blocker: install fails | **Fixed.** Now `PSC_DRY_RUN: "false"` (a string, via `toString \| quote`), set in the ConfigMap. |
| 4 | **ConfigMap namespace hard-coded to `default`.** Install into any other namespace and the ConfigMap goes to `default` while the pod looks for it in its own namespace, giving `CreateContainerConfigError`. *Verified in render.* | `configmap.yaml:5` | 🔴 Blocker outside `default` | **Fixed.** The hard-coded namespace was removed, so Helm uses the release namespace. |
| 5 | **The image can't be pulled.** `psc-pipeline:latest` with `pullPolicy: Always`. No registry is set, and the repo has no Dockerfile. On kind, an image loaded with `kind load` is ignored under `Always`, and Kubernetes tries Docker Hub (`ErrImagePull`). | `values.yaml:7-11` | 🔴 Blocker | **Fixed.** The tag defaults to the chart's `appVersion` (`0.1.0`), and `pullPolicy` is `IfNotPresent`, so an image loaded into kind is used. The Dockerfile is KAN-17. |
| 6 | **`cluster-admin` for the pipeline.** A ClusterRoleBinding gives the job's ServiceAccount full control of every namespace. The comment ("reads its configuration from the cluster") is wrong: the pipeline makes no Kubernetes API calls. Anything that compromises the pod, such as a crafted input file or a poisoned dependency, owns the cluster. | `clusterrolebinding.yaml` | 🔴 Blocker (security) | **Fixed.** The ClusterRoleBinding was deleted. The ServiceAccount has no RBAC permissions, and `automountServiceAccountToken: false` is set, because the pipeline never calls the API. |
| 7 | **Privileged root container.** `privileged: true` and `runAsUser: 0`. That's host-level access, which writing to a volume doesn't need (an `fsGroup` covers that). The comment's justification is wrong. `podSecurityContext` is empty, so there's no `runAsNonRoot`, no dropped capabilities and no seccomp profile. | `values.yaml:48-53` | 🔴 Blocker (security) | **Fixed.** Runs as non-root (UID/GID 10001, `runAsNonRoot`), with `fsGroup` for the output volume, `seccompProfile: RuntimeDefault`, no privilege escalation, all capabilities dropped, and a read-only root filesystem (with an `emptyDir` at `/tmp`). |
| 8 | **Passwords in git and in a ConfigMap.** `postgresPassword: postgres` and `password: psc-password-123` are committed in `values.yaml`. The chart also puts the password inside `DATABASE_URL` in a **ConfigMap**, which anyone with read access to ConfigMaps can see, and which tools often log or diff. Credentials belong in a Secret (ideally an existing one, not a values file). | `values.yaml:106-109`, `configmap.yaml:10` | 🟠 High (security) | **Fixed.** No passwords in values or git. Everything comes from one **existing Secret** (`database.existingSecret`), created before install (the README shows the command with placeholders). The pipeline gets `PGUSER`/`PGPASSWORD`/`PGDATABASE` from it, which libpq adds to a credential-free `DATABASE_URL` (checked locally). On a real install the chart fails early with a clear message if the Secret is missing. |
| 9 | **The database is on `emptyDir`.** The comment says no volume is needed because "the pipeline rebuilds the tables on every run". But the API reads this database **between** runs: any Postgres pod restart or reschedule wipes the served data for up to a week. (The `primary.persistence` key is also ignored by this subchart, which uses `storage.*`; the result is `emptyDir` either way.) | `values.yaml:111-114` | 🟠 High: the API serves nothing after a restart | **Fixed.** `postgres.storage.requestedSize: 2Gi` gives Postgres a PersistentVolumeClaim (rendered as a `volumeClaimTemplate`). |
| 10 | **The input is wrong, and frozen in time.** An init container downloads a **dated** Companies House zip (2026-10-29), and `--input` points at a **dated** `.txt` that may not match the name inside the zip. Every weekly run would reload the same old snapshot (or fail once it's removed). It also needs internet access from the cluster and roughly 15 GB of disk per run. The brief says the input is the file in `data/`. | `values.yaml:19-29`, `cronjob.yaml:32-44` | 🟠 High: stale data, silently | **Fixed (my decision).** The download init container was removed. The `data/` sample is baked into the image, and `pipeline.inputPath` points at it, matching the brief ("the input is the file in `data/`"). For production, the snapshot would land in GCS each week and be read from there (NOTES.md). |
| 11 | **Overlapping runs allowed.** `concurrencyPolicy: Allow`: if a run overruns (or hangs, see #2), the next week's run starts as well. Both share one RWO volume and download to the same file, and the stuck jobs pile up. | `values.yaml:34` | 🟡 Medium | **Fixed.** `concurrencyPolicy: Forbid`. |
| 12 | **Aggressive retries.** `backoffLimit: 10` with `restartPolicy: OnFailure` means a run that fails on bad data retries about 10 times (with re-downloads), delaying the failure signal by hours. A data failure won't fix itself on retry. | `values.yaml:33`, `cronjob.yaml:25` | 🟡 Medium | **Fixed.** `backoffLimit: 1` (one retry for a transient failure), `restartPolicy: Never` (each attempt is a fresh pod, so its logs are kept), and `activeDeadlineSeconds: 3600`. |
| 13 | **No resource requests or limits.** The scheduler can't place the job sensibly, and the pipeline holds the dataset in memory, so it can starve other pods or be OOM-killed without warning. | `values.yaml:55` | 🟡 Medium | **Fixed.** Requests of 250m CPU and 512Mi memory, with a 1Gi memory limit, sized from a measured run on the sample (470 MB peak). The full snapshot needs a different design, not bigger numbers (NOTES.md). |
| 14 | **The run's output is thrown away.** The pipeline writes its JSONL output, data-quality report and quarantine to `OUTPUT_DIR` (default `./output`), which isn't set or mounted, so they disappear with the pod. That's the evidence of what the checks found, which the brief asks for. | `cronjob.yaml` | 🟡 Medium | **Fixed.** `OUTPUT_DIR=/output` is mounted from a 1Gi PVC (`output.persistence`), so the JSONL output, `dq_report.json` and `quarantine.jsonl` survive the pod. |
| 15 | **Unpinned images.** `busybox:latest`, `psc-pipeline:latest` and `appVersion: "latest"` make runs unreproducible: you can't tell which code produced a given week's data. | `values.yaml:10`, `cronjob.yaml:35,47`, `Chart.yaml:6` | 🟡 Medium | **Fixed.** The pipeline image is pinned to `appVersion`. busybox is gone: the wait uses the Postgres image, pinned to major version `17`. A digest pin would be stricter (not fixed, see below). |
| 16 | **Postgres 13.** The subchart's default image is `postgres:13.22`, and Postgres 13 reached end of life in November 2025. | subchart default | 🟡 Medium | **Fixed (my decision).** `postgres.image.tag: "17"` (supported until 2029). 18 moves the data directory this subchart mounts. |
| 17 | **`helm test` always fails.** `test-connection` runs `wget <fullname>:80`, but the chart has no such Service. It's a scaffold leftover. | `templates/tests/test-connection.yaml` | ⚪ Low | **Fixed.** It's replaced by `test-data-loaded`, which runs `psql` against the database and passes only if `company_psc` has rows and one lookup returns. |
| 18 | **Unused scaffold values:** `service`, `ingress`, `autoscaling` and `replicaCount`. A CronJob has none of these. They mislead readers about what the chart does. | `values.yaml:74-95` | ⚪ Low | **Fixed.** The unused values (`service`, `ingress`, `autoscaling`, `replicaCount`) were removed. |
| 19 | **Data volume** is a 50 Gi RWO PVC that's never cleaned. It only exists to hold the download (#10). It's also unclear whether busybox `unzip` overwrites existing files on the second run (it normally prompts without `-o`). *Not verified.* | `pvc.yaml`, `cronjob.yaml:41` | ⚪ Low | **Fixed** by #10: the download and its 50Gi volume are gone. The only volume left is the 1Gi output volume. |
| 20 | **Schedule has no `timeZone`.** It runs Friday 00:00 in the controller's time zone (normally UTC). That's fine for a Thursday snapshot (29 Oct 2026 was a Thursday), but it should be explicit. | `values.yaml:17` | ⚪ Low | **Fixed.** `timeZone: "Etc/UTC"` is now explicit. |
| 21 | **Third-party dependency.** The Postgres subchart comes from a personal chart repo. It's pinned by version and lock digest, which is good, but the repo isn't documented, so `helm dependency build` fails as shipped. | `Chart.yaml:7-11` | ⚪ Low | **Fixed** (documented): `Chart.yaml` has the `helm repo add` command, and `charts/` is gitignored. Vendoring the subchart into our own registry is not fixed (see below). |

## What the chart gets right
- It's a **CronJob**, the right shape for a weekly batch job, with job history limits set.
- The Postgres dependency is **pinned** (version plus `Chart.lock` digest), and it can be switched off with `postgres.enabled`.
- There's a **wait-for-database** step (although it waits for the wrong host, with no timeout).
- Config is passed through **environment variables**, which matches how the pipeline is configured.
- The standard helpers (names, labels) are sound.

## Not fixed, and why

Every finding above has a change. These are the parts of a production-grade chart I chose **not** to do, and why:

| What | Why not |
|---|---|
| **Digest-pinned images** (`postgres@sha256:…`, the pipeline image by digest) | Pinning to a major version (`17`) and to `appVersion` fixes the reproducibility problem for the exercise. Digest pins need a registry and a process to bump them (e.g. Renovate), which is production work. |
| **Running the full 15 GB snapshot in this job** | The pipeline is in-memory and sized for the sample. The real weekly load needs a different design (GCS input, Dataflow/BigQuery, streaming load); see NOTES.md. Raising the memory limit here would hide that. |
| **A managed database** (Cloud SQL) instead of the bundled Postgres | The brief's chart deploys Postgres, and the API's serving store is a production decision; see NOTES.md. `postgres.enabled=false` + `database.host` already supports an external database. |
| **Creating the Secret in the chart** | Deliberate: credentials stay out of values and release history. On GKE the Secret would come from Secret Manager via External Secrets. |
| **A NetworkPolicy** limiting who can reach Postgres | Worth having, but it depends on the cluster's CNI and namespaces. Left for the platform team's conventions. |
| **Failing the run on data-quality threshold breaches** | That's a pipeline behaviour, not the chart; it's an agreed scope cut (KAN-13, NOTES.md). |
| **Passwords containing `'`** | The subchart's init script wraps `USERDB_PASSWORD` in single quotes. Use generated alphanumeric passwords (the README says so). Fixing it means patching the third-party chart. |
| **Vendoring the Postgres subchart** into our own chart registry | A supply-chain control for production. For the exercise, the version is pinned and `Chart.lock` has the digest. |

## Problems my fixes introduced (found on kind)

Deploying showed two problems that `helm lint` and `helm template` couldn't. **I introduced both** with the fixes above:

| # | Problem | How it showed up | What I changed |
|---|---|---|---|
| 22 | **`helm install --wait` never finishes.** The new output volume (#14) only binds when a pod first uses it. Storage classes like kind's `standard` (and GKE's defaults) use `WaitForFirstConsumer`, and no pod uses the volume until the first job runs. | The first install timed out: `PVC is not Bound. phase: Pending`. | Install without `--wait`, then wait for the Postgres StatefulSet rollout (`scripts/kind-deploy.sh`). This is documented in the script and the README. |
| 23 | **The wait for the database never ends as non-root.** Running as UID 10001 (#7) means there's no local user name, so `pg_isready` gives up before connecting ("no attempt"). | The job sat in `Init:0/1` for 10 minutes. Reproduced locally: `psql: error: local user with ID 10001 does not exist`. | `pg_isready … -U postgres` (it doesn't log in, so any name works). The job deadline (#12) meant the stuck run would have failed after an hour rather than hanging for ever. |

## Confirmed on kind (KAN-17)

`scripts/kind-deploy.sh` runs everything on a kind cluster (Kubernetes v1.37.0, via Colima): it creates the cluster, builds and loads the image, creates the Secret with generated passwords, runs `helm upgrade --install`, starts a manual job and runs `helm test`.

| Check | Result |
|---|---|
| Postgres starts and creates the pipeline's user (#1) | Running `PostgreSQL 17.12`, with the `psc` user and database created from the Secret |
| The API accepts the CronJob (#3), in a non-default namespace (#4) | Installed in namespace `psc` |
| The job waits for Postgres, runs and loads (#2, #5, #10) | `accepting connections`, then 29,125 records loaded in 3.3 s, with data quality `ok`. The same counts as the local run |
| One lookup answers the endpoint | `09848973` returns levels 0–1 using `Index Scan using company_psc_pkey` |
| `helm test` (#17) | `Phase: Succeeded`, `company_psc rows: 29125` |
| No cluster permissions or token (#6) | No RoleBindings or ClusterRoleBindings; `automountServiceAccountToken: false` |
| Non-root and locked down (#7) | Pod: UID/GID 10001, `runAsNonRoot`, `RuntimeDefault` seccomp. Container: read-only root, no privilege escalation, all capabilities dropped |
| No credentials in config (#8) | The ConfigMap's `DATABASE_URL` is `postgresql://psc-postgres:5432` |
| A missing Secret fails the install (#8) | `Secret "psc-pipeline-db" not found in namespace …: create it before installing`, and no release is created |
| Data survives a Postgres restart (#9) | Deleted the Postgres pod; after it restarted, `count(*)` was still 29,125 |
| Output survives the pod (#14) | `company_psc.jsonl`, `dq_report.json` and `quarantine.jsonl` are on the output volume, owned by UID 10001 |
