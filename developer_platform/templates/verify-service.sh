#!/usr/bin/env bash
# Run in a generated, synthetic-only kit. No registry push or cluster mutation.
set -euo pipefail
cd "$(dirname "$0")/.."
python tools/scorecard.py .
service=$(python -c 'import json; print(json.load(open("service.json"))["service"])')
mvn -B -ntp verify
report="$service/target/surefire-reports/TEST-com.platformlab.${service//-/_}.ServiceApplicationTest.xml"
python - "$report" <<'PY'
import sys
import xml.etree.ElementTree as ET
test = ET.parse(sys.argv[1]).getroot()
assert int(test.attrib["tests"]) >= 3
assert all(int(test.attrib.get(k, 0)) == 0 for k in ("failures", "errors", "skipped"))
PY
chart=deploy/helm/platform-service
for env in dev prod; do
  helm lint "$chart" -f "profiles/$env.json"
  helm template "$service" "$chart" --namespace "$env" -f "profiles/$env.json" > /dev/null
  helm template "$service" "$chart" --namespace "$env" -f "profiles/$env.json" --show-only templates/deployment.yaml |
    opa eval --stdin-input --data security/deployment.rego --fail-defined --format pretty 'data.platform.deny[_]'
done
image="$service:golden-path-$(python -c 'import uuid; print(uuid.uuid4().hex)')"
cid=""
cleanup() {
  if [[ -n "$cid" ]]; then docker rm -f "$cid" >/dev/null 2>&1 || true; fi
  docker image rm "$image" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'if [[ -n "$cid" ]]; then docker logs "$cid" >&2 || true; fi' ERR
docker build --build-arg "MODULE=$service" -t "$image" .
test "$(docker image inspect --format '{{.Config.User}}' "$image")" = 10001
cid=$(docker run -d --rm --read-only --tmpfs /tmp:rw,nosuid,size=64m --cap-drop=ALL \
  --security-opt=no-new-privileges -p 127.0.0.1::8080 "$image")
address=$(docker port "$cid" 8080/tcp)
[[ $address =~ ^127\.0\.0\.1:[0-9]+$ ]]
for attempt in {1..45}; do
  if curl -fsS --max-time 3 "http://$address/actuator/health/readiness" | grep -q '"status":"UP"'; then
    break
  fi
  sleep 2
done
curl -fsS --max-time 5 "http://$address/actuator/health/readiness" | grep -q '"status":"UP"'
curl -fsS --max-time 5 "http://$address/actuator/health/liveness" | grep -q '"status":"UP"'
curl -fsS --max-time 5 "http://$address/api/status" | python -c \
  'import json,sys; assert json.load(sys.stdin)=={"service":sys.argv[1],"status":"UP"}' "$service"
curl -fsS --max-time 5 "http://$address/actuator/prometheus" > metrics.txt
grep -q 'http_server_requests_seconds_bucket{' metrics.txt
echo "Golden path verification passed: Maven tests, Helm, OPA, non-root image and live API/metrics."
