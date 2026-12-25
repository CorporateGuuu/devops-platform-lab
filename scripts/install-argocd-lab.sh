#!/usr/bin/env bash
# Bootstrap a fresh, disposable kind cluster. The monitoring CRDs only provide
# API types. Install kube-prometheus-stack separately to collect metrics.
set -euo pipefail
trap 'echo "Failed at ${BASH_SOURCE[0]}:$LINENO" >&2' ERR
cd "$(git rev-parse --show-toplevel)"
if [[ "$(kubectl config current-context)" != kind-gitops-lab ]]; then
  echo "Select the disposable kind-gitops-lab context first." >&2
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
base=https://raw.githubusercontent.com
curl -fsSL --retry 3 "$base/argoproj/argo-cd/v3.3.8/manifests/core-install.yaml" -o "$work/core.yaml"
for kind in servicemonitors prometheusrules; do
  url="$base/prometheus-operator/prometheus-operator/v0.80.1/example/prometheus-operator-crd/monitoring.coreos.com_$kind.yaml"
  curl -fsSL --retry 3 "$url" -o "$work/$kind.yaml"
done
(cd "$work" && sha256sum -c - <<'SUMS'
22a821754ca41f6cec019caad5fee36093fe3eb736654e2fac6f81bd3d4293c4  core.yaml
5b3c799bf99cf13012d4f6882a59a79bfd78c6fb8cdd34cecd4408ad7debe931  servicemonitors.yaml
cc3cd2c8fbf4b6d81db4fa70e9f8ad020099b6aad7e3aad23a0ccb79a4afe4f5  prometheusrules.yaml
SUMS
)

for ns in argocd gitops-dev gitops-prod; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done
kubectl apply --server-side -f "$work/servicemonitors.yaml" -f "$work/prometheusrules.yaml"
kubectl apply --server-side -n argocd -f "$work/core.yaml"
# A just-created CRD can have null status.conditions. Some kubectl versions
# fail immediately on that value, before the normal condition watch starts.
crds=(crd/applications.argoproj.io crd/appprojects.argoproj.io
      crd/servicemonitors.monitoring.coreos.com crd/prometheusrules.monitoring.coreos.com)
for attempt in {1..10}; do
  if kubectl wait --for=condition=Established --timeout=90s "${crds[@]}" 2>"$work/wait.err"; then
    break
  fi
  if (( attempt == 10 )) || ! grep -q 'status.conditions accessor error: <nil>' "$work/wait.err"; then
    cat "$work/wait.err" >&2
    exit 1
  fi
  sleep 1
done
kubectl apply -f deploy/argocd/project.yaml
for workload in deployment/argocd-redis deployment/argocd-repo-server statefulset/argocd-application-controller; do
  kubectl rollout status -n argocd "$workload" --timeout=240s
done
