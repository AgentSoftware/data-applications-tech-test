# PSC pipeline image. Build from the repo root:
#   docker build -t psc-pipeline:0.1.0 .
# The tag matches the Helm chart's appVersion.

# Build the wheel in a throwaway stage, so the runtime image has no build tooling.
FROM python:3.13-slim AS build
WORKDIR /src
COPY pyproject.toml ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM python:3.13-slim
# Read-only root filesystem in the chart: don't try to write .pyc files; log straight to stdout.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# psycopg[binary] bundles libpq, which the slim image doesn't have.
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl "psycopg[binary]>=3.2" && rm -rf /wheels

WORKDIR /app
# The input is the sample in data/, unchanged (TASK.md). In production it would come from GCS.
COPY data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz data/

# Same non-root user as the chart's securityContext (runAsUser/runAsGroup 10001).
RUN groupadd --gid 10001 psc && useradd --uid 10001 --gid psc --no-create-home --shell /usr/sbin/nologin psc
USER 10001:10001

ENTRYPOINT ["python", "-m", "psc_pipeline"]
