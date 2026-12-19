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
