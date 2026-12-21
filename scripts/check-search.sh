#!/usr/bin/env bash
# Run against the local compose.search.yaml stack after building the jars.
set -euo pipefail
for port in 18081 18082; do
  curl -fsS --retry 45 --retry-all-errors --max-time 5 --retry-delay 1 \
    "http://127.0.0.1:$port/actuator/health/readiness" | jq -e '.status == "UP"'
done

base=http://127.0.0.1:18082/api/search
count=$(curl -fsS http://127.0.0.1:18081/api/products | jq -e 'length | select(. > 0)')
for attempt in 1 2; do
  curl -fsS -X POST "$base/reindex" | jq -e --argjson count "$count" '.indexed == $count'
  curl -fsS "$base?q=overhead" | jq -e '.total == 1 and .products[0].type == "imagery"'
done
curl -fsS "$base?q=overhead&type=report" | jq -e '.total == 0 and .products == []'
