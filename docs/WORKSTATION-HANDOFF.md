# DevOps Platform Lab workstation handoff

The **devops-platform-lab** workstation uses [CorporateGuuu/devops-platform-lab](https://github.com/CorporateGuuu/devops-platform-lab). All nine milestones are on `main`. The combined implementation was verified at `22498b75ba843ba8104b8ef5fc9ccb03ee38922f`.

## Paste into a new thread

> Resume the devops-platform-lab practice lab. Read docs/WORKSTATION-HANDOFF.md, check the current branch, GitHub PRs and CI, then summarize what has changed since 22498b7. All nine milestones were merged. Recommend a next step and wait for my choice before starting a new milestone.

## Resume work
Before a milestone, read README.md, docs/ (including the learning guides), any AGENTS.md and recent Git history. Check git status and fetch origin main. Preserve local edits. For a new milestone, branch from current origin/main. Check merged PRs and open branches first because this snapshot can age. Use the existing isolated checkout. Do not create a worktree unless requested. Wait for Fitzgerald to choose the next task.

## Completed milestones

1. PostgreSQL persistence with JPA and Flyway, plus H2 for local runs.
2. Prometheus metrics, OpenTelemetry tracing, Grafana and alert rules.
3. Kafka NeedTasked events, transactional outbox and notification worker (PR #1).
4. Argo CD GitOps, automatic dev reconciliation and manual prod sync (PR #2).
5. Elasticsearch catalog search, manual snapshot rebuilds, and a Kinetica migration design note (PR #3). No Kinetica migration was performed.
6. Angular 18 Atlas portal with live catalog, search, assignments, readiness and Playwright (PR #5, merge 0afda20).
7. Python Kubernetes health CLI and Helm values generator with pytest (PR #6, merge 17dfd7b).
8. CycloneDX Java SBOM, Cosign checksums, OPA and orchestrator OAuth2 JWT (PR #7, merge ee072b8).
9. Resilience4j catalog circuit breaker and bounded retries, k6 search load and recovery drills (PR #8, merge 22498b7).

Start future tasks from current `main`. The original milestone branches were independent. See the [learning guides](learn/), [platform overview](THE-FULL-PICTURE.md), [exercises](LAB-EXERCISES.md) and [interview playbook](INTERVIEW-PLAYBOOK.md).

## Operational limits

- Local and dev demos remain open. Keep the Compose stack on loopback. The prod orchestrator needs a matching image, the orchestrator-db Secret and orchestrator-jwt ConfigMap. See docs/learn/08-security.md for setup. Cosign uses an ephemeral key and OPA runs in CI.
- Search serves the last good snapshot while the catalog is offline. It requires a first rebuild and healthy Elasticsearch. The load exercise is a short local check. It does not measure production capacity.
- The GitOps smoke test creates and removes a disposable kind-gitops-lab. The bootstrap now retries the specific null CRD conditions error. No production deployment was requested.

## Milestone conventions
Use working implementations with meaningful tests and CI. No stubs, TODOs or unsupported claims. Run mvn -B -ntp verify. Testcontainers suites should skip cleanly without Docker and run in GitHub Actions. Keep skipped and passed results distinct. Run relevant additional checks, including python -m pytest -q airgap/tests deploy/argocd/tests platform_lab/tests with Helm available.
For each milestone, add a plain-language docs/learn/NN-topic.md guide for Fitzgerald with an analogy, why large programs use it, request flow with file paths, failure symptoms and an interview paragraph. Update README.md, docs/THE-FULL-PICTURE.md, docs/LAB-EXERCISES.md and docs/INTERVIEW-PLAYBOOK.md. Keep the practice-lab framing honest.
For requested milestone PRs, use Fitzgerald Amaniampong’s configured Git identity, open a PR to main, check GitHub Actions, and report actual results. Leave merging to the user unless instructed otherwise.

## Workstation commands

The prepared tools live outside Git. On this workstation start a fresh Bash session and check the checkout before making changes. If the local setup files are absent, use the [README](../README.md), [CI workflow](../.github/workflows/ci.yml) and learning guides for tool versions and installation. A new session may need services restarted.

```bash
cd /workspace/devops-platform-lab
. /workspace/.lab/activate
export PATH="/workspace/.lab/node22/node_modules/.bin:/workspace/.lab:$PATH"
export npm_config_cache=/workspace/.lab/npm NG_CLI_ANALYTICS=false
export PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium
git status -sb
git fetch origin main
git log -5 --oneline --first-parent origin/main
gh pr list
gh run list --branch main --limit 3
```

For a full check, use JDK 21, Maven 3.9+, Node 22, Python with pytest and PyYAML, Helm, OPA, Cosign, jq and Docker. Run at the repository root.

```bash
mvn -B -ntp verify
python -m pytest -q airgap/tests deploy/argocd/tests platform_lab/tests
scripts/check-policy.sh
scripts/sign-build.sh
npm --prefix frontend ci
npm --prefix frontend run build
```

For a disposable integration run with Docker Compose, k6, Chromium and ports 4200, 9200 and 18080–18082 free, use the same shell. This starts one catalog and one orchestrator. The resilience script stops and restarts the catalog. Cleanup removes the disposable stack and its volumes.

```bash
export COMPOSE_FILE=compose.search.yaml:compose.frontend.yaml
docker compose up -d --build
scripts/check-resilience.sh
scripts/check-search.sh
npm --prefix frontend test
```

After testing, remove only the disposable stack you started.

```bash
docker compose down -v
unset COMPOSE_FILE
```

## Verification at 22498b7

PRs #5 through #8 passed their checks and merged in milestone order without conflicts. All five jobs passed on each post-merge main run, including the combined repo at [22498b7](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727250274). Earlier main runs were [#5](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727193706), [#6](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727219670) and [#7](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727235731).

- Maven verify passed all 41 tests with Docker. An offline Maven container without a Docker socket passed 34 and skipped 7 Testcontainers tests.
- All 42 Python tests, six OPA tests, four rendered profile checks and YAML lint passed. CycloneDX and Cosign checks passed, including rejection of an altered checksum manifest.
- The Angular 18 build and all four Chromium Playwright tests passed. The local k6 exercise completed 207 searches with no failed checks. The baseline, outage and recovery p95 values were 32.60, 54.50 and 37.72 ms. The fourth refresh was rejected while the circuit was open and recovery switched the alias.
- The disposable stack was removed. The workstation checkout was clean on main and matched origin/main. No PRs were open at that verification point.
- GitHub Actions warned about Node 20 action runtimes, and npm reported deprecated dependencies. Review upgrades in future maintenance. This verification did not include a production deployment or capacity assessment.

The original workstation kept logs under `/workspace/.lab/main-*.log`. Use the linked CI runs if those files are unavailable. Keep this tracked handoff current when a milestone merges so future threads can resume from GitHub alone.
