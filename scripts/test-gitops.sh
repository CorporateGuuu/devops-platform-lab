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
kubectl -n gitops-dev scale deployment/catalog-service --replicas=2
kubectl -n gitops-dev wait deployment/catalog-service --for=jsonpath='{.spec.replicas}'=1 --timeout=180s
kubectl -n argocd wait "$app" --for=jsonpath='{.status.sync.status}'=Synced --timeout=120s
