#!/usr/bin/env bash
# CI smoke test. Use the checked-out revision and a local image in a fresh cluster.
set -euo pipefail
trap 'echo "Failed at ${BASH_SOURCE[0]}:$LINENO" >&2' ERR
cd "$(git rev-parse --show-toplevel)"
kind create cluster --name gitops-lab --wait 120s
trap 'kind delete cluster --name gitops-lab' EXIT
scripts/install-argocd-lab.sh
kubectl apply --dry-run=server --validate=strict -f deploy/argocd/dev -f deploy/argocd/prod

sha=$(git rev-parse HEAD)
image="ghcr.io/corporateguuu/catalog-service:${sha:0:12}"
docker build --build-arg MODULE=catalog-service -t "$image" .
kind load docker-image --name gitops-lab "$image"
app=application/catalog-service-dev
# The PR is not on main yet. Override only the revision and the image tag in memory.
kubectl patch --local -f deploy/argocd/dev/catalog-service.yaml --type=merge -o yaml \
  -p "{\"spec\":{\"source\":{\"targetRevision\":\"$sha\",\"helm\":{\"valuesObject\":{\"image\":{\"tag\":\"${sha:0:12}\"}}}}}}" |
  kubectl apply -f -

diagnose() {
  kubectl -n argocd describe "$app"
  kubectl -n gitops-dev get pods,events
}
trap diagnose ERR
kubectl -n argocd wait "$app" --for=jsonpath='{.status.sync.status}'=Synced --timeout=240s
kubectl -n gitops-dev rollout status deployment/catalog-service --timeout=180s
kubectl -n argocd wait "$app" --for=jsonpath='{.status.health.status}'=Healthy --timeout=120s
# The catalog is live only in dev. A missing deployment must fail with 1,
# while kubectl/permission failures (2) must fail the test itself.
python -m platform_lab health -n gitops-dev --service catalog-service --context kind-gitops-lab --json |
  jq -e '.healthy and .replicas.ready == 1 and .pods[0].ready'
if python -m platform_lab health -n gitops-prod --service catalog-service --context kind-gitops-lab; then
  echo "Expected an unhealthy result for the empty production namespace" >&2
  exit 1
else
  test "$?" -eq 1
fi
kubectl -n gitops-dev scale deployment/catalog-service --replicas=2
kubectl -n gitops-dev wait deployment/catalog-service --for=jsonpath='{.spec.replicas}'=1 --timeout=180s
kubectl -n argocd wait "$app" --for=jsonpath='{.status.sync.status}'=Synced --timeout=120s

# Rehearse loss of the entire stateless Deployment, not just configuration drift.
# Scope the destructive command explicitly to the freshly created kind cluster.
recovery_started=$SECONDS
old_uid=$(kubectl --context kind-gitops-lab -n gitops-dev get deployment/catalog-service -o jsonpath='{.metadata.uid}')
test -n "$old_uid"
kubectl --context kind-gitops-lab -n gitops-dev delete deployment/catalog-service --wait=true --timeout=60s
new_uid=""
for attempt in $(seq 1 60); do
  new_uid=$(kubectl --context kind-gitops-lab -n gitops-dev get deployment/catalog-service --ignore-not-found -o jsonpath='{.metadata.uid}')
  if [[ -n $new_uid && $new_uid != "$old_uid" ]]; then
    break
  fi
  sleep 2
done
test -n "$new_uid"
test "$new_uid" != "$old_uid"
kubectl --context kind-gitops-lab -n gitops-dev rollout status deployment/catalog-service --timeout=120s
kubectl --context kind-gitops-lab -n argocd wait "$app" --for=jsonpath='{.status.health.status}'=Healthy --timeout=60s
kubectl --context kind-gitops-lab -n argocd wait "$app" --for=jsonpath='{.status.sync.status}'=Synced --timeout=60s
python -m platform_lab health -n gitops-dev --service catalog-service --context kind-gitops-lab --json |
  jq -e '.healthy and .replicas.ready == 1 and .pods[0].ready'
elapsed=$((SECONDS - recovery_started))
echo "Catalog Deployment recreated from Git: new UID and healthy pod; elapsed ${elapsed}s (lab target: 240s)"
test "$elapsed" -le 240
