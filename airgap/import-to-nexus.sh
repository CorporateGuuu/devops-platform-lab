#!/usr/bin/env bash
# High side: verify a bundle, then upload every artifact into a hosted Maven repo in Nexus.
# Usage: NEXUS_URL=https://nexus.internal NEXUS_USER=... NEXUS_PASSWORD=... \
#        ./import-to-nexus.sh bundle.tar.gz maven-airgap-hosted
set -euo pipefail

BUNDLE="${1:?bundle path required}"
REPO="${2:-maven-airgap-hosted}"
: "${NEXUS_URL:?set NEXUS_URL}" "${NEXUS_USER:?set NEXUS_USER}" "${NEXUS_PASSWORD:?set NEXUS_PASSWORD}"

here="$(cd "$(dirname "$0")" && pwd)"

# 1. Never import anything that fails verification.
python3 "${here}/airgap_bundle.py" verify --bundle "${BUNDLE}"

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
tar -xzf "${BUNDLE}" -C "${work}"

# 2. Upload with a plain PUT to the hosted repo, keeping the Maven layout.
count=0
while IFS= read -r -d '' file; do
  rel="${file#"${work}/m2/"}"
  curl --fail --silent --show-error \
       -u "${NEXUS_USER}:${NEXUS_PASSWORD}" \
       --upload-file "${file}" \
       "${NEXUS_URL}/repository/${REPO}/${rel}"
  count=$((count + 1))
done < <(find "${work}/m2" -type f -print0)

echo "imported ${count} artifacts into ${REPO}"
