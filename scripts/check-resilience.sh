#!/usr/bin/env bash
# Use the running, disposable compose.search.yaml lab only.
set -euo pipefail
export COMPOSE_FILE=compose.search.yaml
base=http://127.0.0.1:18082/api/search
alias_index() {
  curl -fsS --max-time 5 http://127.0.0.1:9200/_alias/lab-products |
    jq -er 'keys | select(length == 1) | .[0]'
}
load_phase() {
  echo "Search load during $1"
  k6 run --quiet --no-usage-report load/search.js
}
restore_catalog() {
  docker compose start catalog
  curl -fsS --retry 40 --retry-all-errors --retry-delay 1 --max-time 3 \
    http://127.0.0.1:18081/actuator/health/readiness | jq -e '.status == "UP"'
}

command -v k6 >/dev/null
scripts/check-search.sh
before=$(alias_index)
load_phase baseline
body=$(mktemp)
cleanup() {
  rm -f "$body"
  if [[ $stopped == yes ]]; then
    restore_catalog
  fi
}
stopped=yes
trap cleanup EXIT
docker compose stop catalog
for attempt in 1 2 3 4; do
  status=$(curl -sS --max-time 10 -o "$body" -w '%{http_code}' -X POST "$base/reindex")
  echo "Refresh $attempt returned $status"
  [[ $status == 503 ]]
done
jq -e '.detail | startswith("Catalog circuit open")' "$body"
curl -fsS --max-time 5 http://127.0.0.1:18082/actuator/prometheus |
  grep -E '^catalog_fetch_(rejected|retries)_total'
load_phase outage
[[ $(alias_index) == "$before" ]]

restore_catalog
stopped=no
# Only repeat a rejected request. Never replay an ambiguous write failure.
for attempt in {1..15}; do
  status=$(curl -sS --max-time 20 -o "$body" -w '%{http_code}' -X POST "$base/reindex")
  if [[ $status == 200 ]]; then
    break
  fi
  [[ $status == 503 ]]
  jq -e '.detail | startswith("Catalog circuit open")' "$body" >/dev/null
  sleep 1
done
[[ $status == 200 ]]
jq -e '.indexed > 0' "$body"
after=$(alias_index)
[[ $after != "$before" ]]
echo "Snapshot changed from $before to $after"
load_phase recovery
