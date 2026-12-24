#!/usr/bin/env bash
# Run from the repo root after mvn verify. Use a fresh key for each practice run.
set -euo pipefail
mvn -B -ntp org.cyclonedx:cyclonedx-maven-plugin:2.9.1:makeAggregateBom -DoutputFormat=json
jq -e '.bomFormat == "CycloneDX" and
  (["catalog-service","search-service","orchestrator-service","notification-service",
    "spring-security-oauth2-resource-server"] - [.components[].name] == [])' target/bom.json
keys=$(mktemp -d)
trap 'rm -rf "$keys"' EXIT
export COSIGN_PASSWORD
COSIGN_PASSWORD=$(openssl rand -hex 32)
cosign generate-key-pair --output-key-prefix "$keys/build"
cp "$keys/build.pub" target/build.pub
sha256sum target/bom.json {catalog,notification,orchestrator,search}-service/target/*-service.jar > target/SHA256SUMS
cosign sign-blob --yes --tlog-upload=false --key "$keys/build.key" \
  --output-signature target/build.sig target/SHA256SUMS
verify() {
  cosign verify-blob --insecure-ignore-tlog --key target/build.pub --signature target/build.sig "$1"
}
verify target/SHA256SUMS
sha256sum --check target/SHA256SUMS
cp target/SHA256SUMS "$keys/changed"
echo 'modified' >> "$keys/changed"
if verify "$keys/changed" 2>/dev/null; then
  echo "Cosign accepted a changed manifest" >&2
  exit 1
fi
echo "Cosign rejected the changed manifest"
