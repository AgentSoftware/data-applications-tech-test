# Review of psc-pipeline at b4d2c92

Request changes. I rendered release `check` in namespace `exercise` with the locked postgres 1.1.8 chart. These findings refer to the original templates.

| Severity | Location | Finding |
|---|---|---|
| Critical | clusterrolebinding, values | The job can administer the cluster and runs privileged as root. Injecting environment variables needs no Kubernetes API access. |
| Critical | configmap, helpers, values | Known passwords committed and exposed in a ConfigMap and URL. Special characters can also break the URL. |
| Blocker | values, StatefulSet | The dependency ignores auth and primary.persistence. Rendered Postgres has no initial password, application database or user configuration. Data lives on emptyDir. |
| Blocker | helpers, cronjob, NOTES | Service renders as check-postgres. Both clients use postgres. The TCP loop can wait forever and cannot verify login. Disabling Postgres leaves no working external configuration. |
| Blocker | configmap, cronjob | ConfigMap forced into default, invisible to exercise. PSC_DRY_RUN renders as a boolean where Kubernetes requires a string. |
| Blocker | cronjob, values | Downloads a fixed full ZIP through an unquoted shell substitution. Wrong dataset and path. Repeat unzip on a shared 50Gi claim risks prompts or stale files. No application image supplied. |
| High | cronjob, values | Concurrent jobs can race. Ten retries, no deadline and no resource budget make repeated failures expensive. Latest tags and Always impede local deployment and reproducibility. |
| Medium | tests, NOTES, helpers | wget targets a nonexistent HTTP service. Commands ignore namespace and reuse job names. CronJob names can exceed 52 characters. |
| Low | values, Chart.yaml | Dead ingress, replicas and autoscaling settings imply a web service. Schedule has no explicit time zone. |

## Changes in table order

1. Removed the binding and custom service account. The pipeline runs as UID 10001 with no API token, writable root filesystem, extra capabilities or privilege escalation.
2. Use two existing namespace Secrets. Only Postgres receives the admin password. The job gets separate libpq environment variables. Treat the original example passwords as public.
3. Use settings, userDatabase and storage.requestedSize. Postgres 16.10 stores data on a 1Gi claim. Keep the locked subchart for this exercise. Its initialization script interpolates SQL, so use the documented fixed identifiers and generated hex passwords.
4. Use the dependency's fullname helper and service port. The real connection has a timeout and the Job retries with a deadline. Removed the unsupported external DB switch.
5. Removed the ConfigMap and unused dry-run variable. The image accepts --check locally.
6. Package the unchanged sample with the code. No download, shell or staging claim. Each Friday reruns this sample until the image is updated.
7. Forbid scheduled overlap, bound retries and runtime, request CPU and memory, limit memory and use versioned tags. The DB serializes manual writers too. Tags remain mutable. Digest pinning and automated patch updates need a release process.
8. Removed the HTTP hook. Verify the actual Job and query in README instead. Updated release instructions and bounded the CronJob name.
9. Removed unused values and set UTC explicitly.

This remains a single database with no failover or backup automation. Acceptable for a reproducible sample. A retained claim needs the original credentials on reinstall. A real deployment would need managed credentials, recovery tests and platform-specific network rules.
