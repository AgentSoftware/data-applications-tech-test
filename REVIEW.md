# Review: `kubernetes/helm/psc-pipeline`

This is a review of the chart **as received** (commits `7ad692a`, `ade5a41` and `3bd5dca`), written before any change to it, as I'd review a teammate's pull request. The **What I changed** column is filled in by the fix commits that follow (KAN-16).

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
| 1 | **Postgres never starts.** Credentials are set under `postgres.auth.*`, but the groundhog2k chart has no `auth` key: it reads `settings.superuserPassword` and `userDatabase.{name,user,password}`. So the rendered StatefulSet gets **no `POSTGRES_PASSWORD`** (its only env var is `PGDATA`) and no Secret is rendered. The official `postgres` image refuses to initialise without a superuser password, and the `psc` user and database are never created. *Verified in render; refusal to start expected.* | `values.yaml:103-110` | 🔴 Blocker: no database, so nothing to load into | |
| 2 | **Wrong database host.** `DATABASE_URL` and the `wait-for-postgres` init container both use `postgres`, but the subchart's Service is `<release>-postgres` (`rel-postgres` when rendered). The init container loops **forever**: it has no timeout, and the job has no `activeDeadlineSeconds`. So the pipeline never starts and the job never fails, and no alert fires. `NOTES.txt` uses the same wrong name. *Verified in render.* | `_helpers.tpl:68`, `cronjob.yaml:48`, `NOTES.txt:11` | 🔴 Blocker: hangs silently | |
| 3 | **`PSC_DRY_RUN` renders as a YAML boolean** (`value: false`). `EnvVar.value` must be a string, so the API server should reject the CronJob and `helm install` fails. *Rendered output verified; rejection expected.* | `cronjob.yaml:60` | 🔴 Blocker: install fails | |
| 4 | **ConfigMap namespace hard-coded to `default`.** Install into any other namespace and the ConfigMap goes to `default` while the pod looks for it in its own namespace, giving `CreateContainerConfigError`. *Verified in render.* | `configmap.yaml:5` | 🔴 Blocker outside `default` | |
| 5 | **The image can't be pulled.** `psc-pipeline:latest` with `pullPolicy: Always`. No registry is set, and the repo has no Dockerfile. On kind, an image loaded with `kind load` is ignored under `Always`, and Kubernetes tries Docker Hub (`ErrImagePull`). | `values.yaml:7-11` | 🔴 Blocker | |
| 6 | **`cluster-admin` for the pipeline.** A ClusterRoleBinding gives the job's ServiceAccount full control of every namespace. The comment ("reads its configuration from the cluster") is wrong: the pipeline makes no Kubernetes API calls. Anything that compromises the pod, such as a crafted input file or a poisoned dependency, owns the cluster. | `clusterrolebinding.yaml` | 🔴 Blocker (security) | |
| 7 | **Privileged root container.** `privileged: true` and `runAsUser: 0`. That's host-level access, which writing to a volume doesn't need (an `fsGroup` covers that). The comment's justification is wrong. `podSecurityContext` is empty, so there's no `runAsNonRoot`, no dropped capabilities and no seccomp profile. | `values.yaml:48-53` | 🔴 Blocker (security) | |
| 8 | **Passwords in git and in a ConfigMap.** `postgresPassword: postgres` and `password: psc-password-123` are committed in `values.yaml`. The chart also puts the password inside `DATABASE_URL` in a **ConfigMap**, which anyone with read access to ConfigMaps can see, and which tools often log or diff. Credentials belong in a Secret (ideally an existing one, not a values file). | `values.yaml:106-109`, `configmap.yaml:10` | 🟠 High (security) | |
| 9 | **The database is on `emptyDir`.** The comment says no volume is needed because "the pipeline rebuilds the tables on every run". But the API reads this database **between** runs: any Postgres pod restart or reschedule wipes the served data for up to a week. (The `primary.persistence` key is also ignored by this subchart, which uses `storage.*`; the result is `emptyDir` either way.) | `values.yaml:111-114` | 🟠 High: the API serves nothing after a restart | |
| 10 | **The input is wrong, and frozen in time.** An init container downloads a **dated** Companies House zip (2026-10-29), and `--input` points at a **dated** `.txt` that may not match the name inside the zip. Every weekly run would reload the same old snapshot (or fail once it's removed). It also needs internet access from the cluster and roughly 15 GB of disk per run. The brief says the input is the file in `data/`. | `values.yaml:19-29`, `cronjob.yaml:32-44` | 🟠 High: stale data, silently | |
| 11 | **Overlapping runs allowed.** `concurrencyPolicy: Allow`: if a run overruns (or hangs, see #2), the next week's run starts as well. Both share one RWO volume and download to the same file, and the stuck jobs pile up. | `values.yaml:34` | 🟡 Medium | |
| 12 | **Aggressive retries.** `backoffLimit: 10` with `restartPolicy: OnFailure` means a run that fails on bad data retries about 10 times (with re-downloads), delaying the failure signal by hours. A data failure won't fix itself on retry. | `values.yaml:33`, `cronjob.yaml:25` | 🟡 Medium | |
| 13 | **No resource requests or limits.** The scheduler can't place the job sensibly, and the pipeline holds the dataset in memory, so it can starve other pods or be OOM-killed without warning. | `values.yaml:55` | 🟡 Medium | |
| 14 | **The run's output is thrown away.** The pipeline writes its JSONL output, data-quality report and quarantine to `OUTPUT_DIR` (default `./output`), which isn't set or mounted, so they disappear with the pod. That's the evidence of what the checks found, which the brief asks for. | `cronjob.yaml` | 🟡 Medium | |
| 15 | **Unpinned images.** `busybox:latest`, `psc-pipeline:latest` and `appVersion: "latest"` make runs unreproducible: you can't tell which code produced a given week's data. | `values.yaml:10`, `cronjob.yaml:35,47`, `Chart.yaml:6` | 🟡 Medium | |
| 16 | **Postgres 13.** The subchart's default image is `postgres:13.22`, and Postgres 13 reached end of life in November 2025. | subchart default | 🟡 Medium | |
| 17 | **`helm test` always fails.** `test-connection` runs `wget <fullname>:80`, but the chart has no such Service. It's a scaffold leftover. | `templates/tests/test-connection.yaml` | ⚪ Low | |
| 18 | **Unused scaffold values:** `service`, `ingress`, `autoscaling` and `replicaCount`. A CronJob has none of these. They mislead readers about what the chart does. | `values.yaml:74-95` | ⚪ Low | |
| 19 | **Data volume** is a 50 Gi RWO PVC that's never cleaned. It only exists to hold the download (#10). It's also unclear whether busybox `unzip` overwrites existing files on the second run (it normally prompts without `-o`). *Not verified.* | `pvc.yaml`, `cronjob.yaml:41` | ⚪ Low | |
| 20 | **Schedule has no `timeZone`.** It runs Friday 00:00 in the controller's time zone (normally UTC). That's fine for a Thursday snapshot (29 Oct 2026 was a Thursday), but it should be explicit. | `values.yaml:17` | ⚪ Low | |
| 21 | **Third-party dependency.** The Postgres subchart comes from a personal chart repo. It's pinned by version and lock digest, which is good, but the repo isn't documented, so `helm dependency build` fails as shipped. | `Chart.yaml:7-11` | ⚪ Low | |

## What the chart gets right
- It's a **CronJob**, the right shape for a weekly batch job, with job history limits set.
- The Postgres dependency is **pinned** (version plus `Chart.lock` digest), and it can be switched off with `postgres.enabled`.
- There's a **wait-for-database** step (although it waits for the wrong host, with no timeout).
- Config is passed through **environment variables**, which matches how the pipeline is configured.
- The standard helpers (names, labels) are sound.

## Not fixed, and why

*To fill in with the fixes (KAN-16).*
