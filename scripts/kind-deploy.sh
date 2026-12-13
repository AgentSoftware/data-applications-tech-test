#!/usr/bin/env bash
# Deploy the PSC pipeline to a local kind cluster, run it once and check the result.
#
#   scripts/kind-deploy.sh            # create cluster (if needed), build, install, run, test
#   scripts/kind-deploy.sh --delete   # delete the cluster
#
# Needs docker (or colima), kind, kubectl and helm. Database passwords are generated here and
# only ever stored in the cluster's Secret.
set -euo pipefail

CLUSTER=${CLUSTER:-psc}
NAMESPACE=${NAMESPACE:-psc}
RELEASE=${RELEASE:-psc}
CHART=kubernetes/helm/psc-pipeline
TAG=$(awk -F'"' '/^appVersion:/ {print $2}' "$CHART/Chart.yaml")
IMAGE=psc-pipeline:$TAG
SECRET=psc-pipeline-db

cd "$(dirname "$0")/.."

if [[ ${1:-} == --delete ]]; then
  kind delete cluster --name "$CLUSTER"
  exit 0
fi

step() { printf '\n==> %s\n' "$*"; }

step "kind cluster '$CLUSTER'"
kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --wait 120s
kubectl config use-context "kind-$CLUSTER" >/dev/null

step "build and load $IMAGE"
docker build -t "$IMAGE" .
kind load docker-image "$IMAGE" --name "$CLUSTER"

step "namespace and database Secret"
kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
if ! kubectl -n "$NAMESPACE" get secret "$SECRET" >/dev/null 2>&1; then
  # Alphanumeric only: the subchart's init script quotes the password with ' (see REVIEW.md).
  gen() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32; }
  kubectl -n "$NAMESPACE" create secret generic "$SECRET" \
    --from-literal=POSTGRES_PASSWORD="$(gen)" \
    --from-literal=POSTGRES_DB=psc \
    --from-literal=USERDB_USER=psc \
    --from-literal=USERDB_PASSWORD="$(gen)"
fi

step "chart dependencies"
helm repo add groundhog2k https://groundhog2k.github.io/helm-charts/ >/dev/null 2>&1 || true
helm dependency build "$CHART"

step "helm upgrade --install $RELEASE"
# No --wait: the output volume only binds when the first job's pod uses it (kind's and GKE's default
# storage classes are WaitForFirstConsumer), so Helm would wait for it forever. Wait for Postgres instead.
helm upgrade --install "$RELEASE" "$CHART" -n "$NAMESPACE"
kubectl -n "$NAMESPACE" rollout status statefulset -l "app.kubernetes.io/instance=$RELEASE" --timeout 5m

step "run the pipeline now (instead of waiting for Friday)"
JOB="$RELEASE-manual-$(date +%s)"
CRONJOB=$(kubectl -n "$NAMESPACE" get cronjob -l "app.kubernetes.io/instance=$RELEASE" -o name)
kubectl -n "$NAMESPACE" create job "$JOB" --from="$CRONJOB"
kubectl -n "$NAMESPACE" wait --for=condition=complete "job/$JOB" --timeout=10m &
WAIT_OK=$!
kubectl -n "$NAMESPACE" wait --for=condition=failed "job/$JOB" --timeout=10m >/dev/null 2>&1 &
WAIT_FAIL=$!
# Stream logs once the pipeline container starts (after the wait-for-database init container).
until kubectl -n "$NAMESPACE" logs "job/$JOB" -c pipeline -f 2>/dev/null; do sleep 3; done
if wait "$WAIT_OK"; then kill "$WAIT_FAIL" 2>/dev/null || true; else
  echo "job $JOB failed or timed out"; kubectl -n "$NAMESPACE" describe "job/$JOB" | tail -20; exit 1
fi

step "helm test: is the data loaded?"
helm test "$RELEASE" -n "$NAMESPACE" --logs

step "done"
echo "Look up a company:"
cat <<EOS
  kubectl -n $NAMESPACE exec ${RELEASE}-postgres-0 -c postgres -- sh -c \\
    'psql -U "\$USERDB_USER" -d "\$POSTGRES_DB" -c "SELECT jsonb_pretty(payload) FROM company_psc WHERE company_number = '"'"'09848973'"'"'"'
EOS
