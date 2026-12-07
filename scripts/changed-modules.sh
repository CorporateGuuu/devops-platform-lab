#!/usr/bin/env bash
# Prints the Maven modules touched since a base ref, comma-separated, for:
#   mvn -pl "$(scripts/changed-modules.sh origin/main)" -am verify
# -am ("also make") adds whatever those modules depend on, so a change to a
# single service rebuilds that service and its upstream libraries, not all of them.
#
# If a shared file changed (parent POM, common library, CI config), every module
# is affected, so it prints "ALL" and the caller should run the full build.
set -euo pipefail

BASE_REF="${1:-origin/main}"
cd "$(git rev-parse --show-toplevel)"

changed="$(git diff --name-only "${BASE_REF}"...HEAD)"
if [[ -z "${changed}" ]]; then
  exit 0
fi

modules="$(sed -n 's:.*<module>\(.*\)</module>.*:\1:p' pom.xml)"

if grep -qE '^(pom\.xml|common/|Dockerfile|Jenkinsfile|\.gitlab-ci\.yml)' <<<"${changed}"; then
  echo "ALL"
  exit 0
fi

selected=()
for m in ${modules}; do
  if grep -q "^${m}/" <<<"${changed}"; then
    selected+=("${m}")
  fi
done

(IFS=,; echo "${selected[*]:-}")
