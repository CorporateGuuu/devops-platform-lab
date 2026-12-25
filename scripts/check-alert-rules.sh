#!/usr/bin/env bash
# Renders the chart's PrometheusRule exactly as Helm would ship it, then:
#   1. promtool check rules -> the PromQL parses and the rule file is valid
#   2. promtool test rules  -> the alerts fire (and stay quiet) on made-up metric data
# Needs helm, promtool and yq on PATH. Run from the repo root.
set -euo pipefail

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

# Release "orchestrator-service" in namespace "lab": the job/namespace labels the tests use.
helm template orchestrator-service deploy/helm/platform-service --namespace lab \
  --set metrics.prometheusRule.enabled=true \
  --show-only templates/prometheusrule.yaml \
  | yq '.spec' > "$out/rendered-rules.yaml"   # PrometheusRule.spec is a plain Prometheus rule file

cp deploy/observability/alert-rules.test.yaml "$out/"
promtool check rules "$out/rendered-rules.yaml"
promtool test rules "$out/alert-rules.test.yaml"

# Render the independent SLO PrometheusRule with the same scoped labels.
helm template orchestrator-service deploy/helm/platform-service --namespace lab \
  --set metrics.prometheusRule.enabled=true --set metrics.slo.enabled=true \
  --show-only templates/slo-rule.yaml | yq '.spec' > "$out/slo-rules.yaml"
cp deploy/observability/slo-rules.test.yaml "$out/"
promtool check rules "$out/slo-rules.yaml"
promtool test rules "$out/slo-rules.test.yaml"

# Invalid objectives must not render. Do not accept a zero-sized error budget.
if helm template orchestrator-service deploy/helm/platform-service --namespace lab \
  --set metrics.prometheusRule.enabled=true --set metrics.slo.availabilityObjective=1 > "$out/invalid.yaml" 2> "$out/invalid.err"; then
  echo "Expected an invalid availability objective to fail rendering" >&2
  exit 1
fi
grep -Fq 'metrics.slo.availabilityObjective must be between 0 and 1' "$out/invalid.err"
