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
