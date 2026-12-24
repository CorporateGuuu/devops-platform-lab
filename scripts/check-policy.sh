#!/usr/bin/env bash
set -euo pipefail
opa test security -v
for file in deploy/environments/{dev,prod}/*.yaml; do
  service=$(basename "$file" .yaml)
  rule=deny
  if [[ $file == deploy/environments/prod/orchestrator-service.yaml ]]; then
    rule=deny_prod
  fi
  echo "Checking $file"
  helm template "$service" deploy/helm/platform-service -f "$file" --show-only templates/deployment.yaml |
    opa eval --stdin-input --data security/deployment.rego --fail-defined --format pretty "data.platform.$rule[_]"
done
