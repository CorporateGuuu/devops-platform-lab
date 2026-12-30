# DevOps Platform Lab workstation handoff

The **devops-platform-lab** workstation uses [CorporateGuuu/devops-platform-lab](https://github.com/CorporateGuuu/devops-platform-lab). All eighteen milestones are on `main`. Milestone 18 merged at `0e021972f55d31f92cf9599fc549cc6a4d9e83ac` (PR #18) after all thirteen pre-merge jobs passed. Exact merge-commit CI 52809975979 passed all thirteen jobs. Milestone 19 — Kubernetes Service Mesh and Zero Trust Networking is the owner-approved next workstream. Check current main and any open PR before continuing.

## Paste into a new thread

> Resume the devops-platform-lab practice lab. Read docs/WORKSTATION-HANDOFF.md, check current main, GitHub PRs and CI, then summarize changes since 0e02197. All eighteen milestones were merged; the exact Milestone 18 merge run 52809975979 passed all thirteen jobs. Resume Milestone 19 Kubernetes Service Mesh and Zero Trust Networking if open. Leave merging to Fitzgerald's explicit approval.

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
10. Disaster recovery: checksummed PostgreSQL backup and fresh restore, derived Elasticsearch reconstruction, measured recovery objectives, and stateless Kubernetes Deployment recreation (PR #10, merge a04386a).

11. Site reliability engineering: observed 30-day request availability SLO and budget, multi-window burn alerts, namespace-aware Grafana and a fail-closed release review reader (PR #11, merge 7658eab).

12. Platform engineering: self-service golden-path scaffold, ownership metadata, nine-category scorecard, generated verification workflow and actual live service verification (PR #12, merge a1c1d68).

13. Progressive delivery: live canary and blue-green routes against two disposable Helm releases in kind, fail-closed SRE fixture input, candidate loss and verified stable rollback (PR #13, merge ebb6247).

14. Kubernetes autoscaling and capacity management: real Metrics Server, CPU HPA scaling between two and four replicas, resource reservations, disruption-budget eviction denial, bounded load and recovery (PR #14, merge 472ee80).

15. Kubernetes multi-tenancy and runtime security: real policy-enforced tenant network matrices, narrowly scoped RBAC, tokenless workloads, quota and LimitRange admission, Restricted Pod Security Admission and cleanup (PR #15, merge ff79d8c).

16. Software supply chain security: real OCI signature, SLSA v1 provenance, container CycloneDX SBOM, immutable digest release gate, negative tamper checks, digest-pinned Helm render and live catalog readiness (PR #16, merge 19dac79).

17. Kubernetes admission control and policy governance: native CEL policies, staged warning and enforce bindings, exact same-workflow verified image identity, Pod and Deployment updates and ephemeral container checks, and live developer RBAC restrictions (PR #17, merge 0c3c82c).

18. Kubernetes workload identity and Secrets rotation: explicit Pod/audience-bound projected tokens, actual API authentication and least-privilege RBAC, Secret volume refresh vs environment snapshot, and deletion/recreation revocation (PR #18, merge 0e02197).

Start future tasks from current `main`. The original milestone branches were independent. See the [learning guides](learn/), [platform overview](THE-FULL-PICTURE.md), [exercises](LAB-EXERCISES.md) and [interview playbook](INTERVIEW-PLAYBOOK.md).

## Operational limits

- Local and dev demos remain open. Keep the Compose stack on loopback. The prod orchestrator needs a matching image, the orchestrator-db Secret and orchestrator-jwt ConfigMap. See docs/learn/08-security.md for setup. Cosign uses an ephemeral key and OPA runs in CI.
- Search serves the last good snapshot while the catalog is offline. It requires a first rebuild and healthy Elasticsearch. The load exercise is a short local check. It does not measure production capacity.
- The GitOps smoke test creates and removes a disposable kind-gitops-lab. The bootstrap now retries the specific null CRD conditions error and checks recreation of a deleted catalog Deployment. No production deployment was requested.
- The recovery drill creates a randomly named disposable Compose project with loopback dynamic ports. Its logical dump is not PITR, and Deployment recreation is not full cluster or volume recovery. Kafka is disabled. Only the JSON report is uploaded in CI; no production backup schedule is installed.

- The SRE release-review reader is read-only; a favorable result is not an authorization to deploy. The metric covers instrumented API requests only. Missing traffic is unknown, not perfect availability; this is not an SLA.

- Golden-path service kits contain synthetic data only and an intentionally non-routable registry. Static scorecard success is not production readiness, and the generated CI is verify-only; it never publishes or deploys.

- The progressive delivery exercise uses a bounded loopback gateway and two Helm releases of the same catalog image. Synthetic SRE inputs test hold/unknown and rollback; there is no production ingress, rollout controller, live SLO or real release authorization.

- The capacity exercise uses synthetic HTTP load, a disposable kind cluster, and lab-only Metrics Server kubelet TLS relaxation. It verifies pod scaling, not node scaling, production capacity or actual cloud spend.

- The tenant exercise uses two synthetic namespaces in a private disposable kind cluster, direct pod-IP HTTP, impersonated API requests and server-side dry-run admission negatives. It is not a production tenant boundary, token-issuance test or runtime threat detection platform.

- The supply-chain exercise uses a disposable loopback registry, temporary signing keys and test-only HTTP/transparency exceptions. It is not a production release, vulnerability scan, SLSA certification or cluster admission mechanism.

- The admission exercise uses native CEL and scoped bindings in a disposable kind cluster, same-run verified CI evidence, real API dry-runs and zero-replica/scheduling-gated fixtures. It does not perform independent in-cluster signature verification, audit collection, production enforcement or runtime rollout.

- The workload identity exercise uses synthetic Secret values and Pod-bound tokens in a private disposable kind cluster. It verifies Kubernetes API and application audience boundaries, not cloud workload identity federation or production Secret rotation. No actual credentials are published.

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
python -m unittest discover -s recovery_lab/tests -v
python -m unittest discover -s sre_lab/tests -v
python -m unittest discover -s developer_platform/tests -v
python -m unittest discover -s progressive_lab/tests -v
python -m unittest discover -s capacity_lab/tests -v
python -m unittest discover -s tenant_lab/tests -v
python -m unittest discover -s supply_chain_lab/tests -v
python -m unittest discover -s admission_lab/tests -v
python -m unittest discover -s identity_lab/tests -v
scripts/check-alert-rules.sh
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

## Milestone 18 verification at 0e02197

[PR #18](https://github.com/CorporateGuuu/devops-platform-lab/pull/18) merged with Fitzgerald's explicit approval after [pre-merge CI 52802067507](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52802067507) passed all thirteen jobs on head 6934f8182e4efd61f5552a79622094c99ccbc477. Pre-merge workload-identity report artifact: 18262024548.

[Exact post-merge CI 52809975979](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52809975979) passed all thirteen jobs on merge commit 0e021972f55d31f92cf9599fc549cc6a4d9e83ac. [Workload-identity job 163468922486](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52809975979/job/163468922486) passed eleven unit tests and 24 live checks, including real API 401/403 responses, audience restriction and scoped RBAC, Secret volume refresh vs environment snapshot, Pod-bound API/application token invalidation on deletion and same-name replacement Pod isolation. Post-merge report artifact: 18263799727. Synthetic credentials stayed in a disposable cluster; hosted CI supplied live evidence because the original workstation checkout and local Docker/kind/kubectl were unavailable.

See the [Milestone 18 learning guide](learn/18-workload-identity-secrets-rotation.md) for commands and constraints. Profile PR #2 was separately merged and published; its Markdown-only repository has no configured CI for that merge.

## Milestone 17 verification at 0c3c82c

[PR #17](https://github.com/CorporateGuuu/devops-platform-lab/pull/17) merged with Fitzgerald's explicit conditional approval after [pre-merge CI 52597442233](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52597442233) passed all twelve jobs on head 627e0f34f5d340523dce6b9c2a57f5e89eb819fa. Admission job 162755349729 passed twelve unit tests and live native Kubernetes validation. Pre-merge artifact: 18176809025.

[Exact post-merge CI 52800669459](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52800669459) passed all twelve jobs on merge commit 0c3c82c24357da102923bbfc95931af11b63ee60. Admission job 163437564592 passed twelve regressions, actual named warning/denial, approved and unselected control paths, mutable tag/digest/registry/owner/init-container refusals, Pod and Deployment update checks, ephemeral container admission, developer RBAC refusals and warning-to-enforcement promotion. Persisted fixtures remained unchanged and the kind cluster was removed. Post-merge admission report artifact: 18262535767.

```bash
python -m unittest discover -s admission_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence admission-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
python -m admission_lab --supply-report supply-evidence/rehearsal-01/report.json --output admission-evidence/rehearsal-01
```

See [Milestone 17](learn/17-admission-policy-governance.md). Tests ran in hosted CI because the original checkout and local Docker/kind/kubectl were unavailable. No production deployment or audit collection was performed.

## Milestone 16 verification at 19dac79

[PR #16](https://github.com/CorporateGuuu/devops-platform-lab/pull/16) merged with Fitzgerald's explicit conditional approval after [pre-merge CI 52595944134](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52595944134) passed all eleven jobs on head 9ce1f81605f6a068947c4e51c182bd0c57a7cf6a. The original run 52537579485 and targeted retry passed ten jobs but timed out at the Argo CD Redis rollout. The first preload fix exposed a kind multi-platform image archive import failure (run 52595470899). The final fix preloads exact release-manifest image references using the node platform only and records readiness diagnostics; no images, versions or required assertions were substituted or skipped. GitOps job 162749173066 passed actual reconciliation and recreated the deleted catalog Deployment with a new UID and healthy pod in 8 seconds.

The supply-chain job passed fifteen regressions, OCI signature and signed SLSA v1 provenance, real Syft CycloneDX inventory, six negative checks, unchanged digest verification after tag substitution, digest-pinned Helm rendering, actual container readiness and cleanup. Pre-merge report artifact: 18176830948.

[Exact post-merge CI 52597208242](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52597208242) passed all eleven jobs on merge commit 19dac79. The supply-chain report artifact is 18176908350. The handoff-only run 52597331795 also passed 11/11.

```bash
python -m unittest discover -s supply_chain_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
```

See [Milestone 16](learn/16-software-supply-chain-security.md). Hosted CI supplied live evidence; the original workstation checkout, Docker, kind and kubectl were unavailable here. No production release or cluster was touched.

## Milestone 15 verification at ff79d8c

[PR #15](https://github.com/CorporateGuuu/devops-platform-lab/pull/15) merged with Fitzgerald's explicit approval after [pre-merge CI 52170750471](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52170750471) passed all ten jobs at head 8b6314d. Initial run 52170410804 passed live network isolation but failed the privileged dry-run fixture because ordinary Pod API validation rejected contradictory privilege settings before Pod Security Admission. The structurally valid dry-run fixture was corrected; no security checks were weakened.

[Post-merge CI 52535977856](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52535977856) passed all ten jobs on the exact merge commit. The tenant-security job passed ten unit tests, a four-path positive baseline, three consecutive matrices with six local HTTP 200s and six cross-tenant timeouts, four tokenless workloads, real impersonated RBAC allowed/denied requests, and both namespaces' quota, LimitRange and Restricted Pod Security admission checks. The disposable cluster/image were removed. Tenant security report artifact: 18151021766.

```bash
python -m unittest discover -s tenant_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p tenant-evidence
python -m tenant_lab --output tenant-evidence/rehearsal-01
```

See [the tenant security guide](learn/15-kubernetes-tenancy-security.md). Live evidence came from GitHub Actions because the workstation checkout and local Docker/Helm/Maven were unavailable. No shared or production cluster was touched.

## Milestone 14 verification at 472ee80

[PR #14](https://github.com/CorporateGuuu/devops-platform-lab/pull/14) merged with Fitzgerald's explicit approval after [pre-merge CI 52166422885](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52166422885) passed all nine jobs at head f19c8ca. Earlier run 52163924526 passed capacity but encountered GitOps readiness timeout and Galaxy HTTP 503. GitOps passed on retry; the Ansible job passed after using the official ansible.posix 2.1.0 release commit, verifying the installed version and running lint offline. Air-gap requirements were unchanged; no checks were bypassed.

[Post-merge CI 52167272165](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52167272165) passed all nine jobs on the exact merge commit. The capacity job passed 15 tests, real CPU HPA scale-out and scale-in, a PDB-denied voluntary eviction, 90,557 successful HTTP load requests and 3,414 successful recovery requests, both with zero errors. It deleted the disposable cluster. Capacity report artifact: 17999720686.

```bash
python -m unittest discover -s capacity_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p capacity-evidence
python -m capacity_lab --output capacity-evidence/rehearsal-01
```

See [the capacity guide](learn/14-autoscaling-capacity.md). The original workstation checkout and local Maven, Helm, Docker and kind were not available in this session, so live evidence came from GitHub Actions. No production infrastructure was changed.

## Milestone 11 verification at 7658eab

[PR #11](https://github.com/CorporateGuuu/devops-platform-lab/pull/11) merged with Fitzgerald's approval after all six jobs passed in [pre-merge run 51854084195](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51854084195).

[Post-merge run 51862712502](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51862712502): Maven, Helm, Terraform, disaster recovery and Ansible/air-gap passed. The first GitOps attempt failed downloading Argo CD (HTTP 503 after four attempts in `scripts/install-argocd-lab.sh:15`). The cluster was cleaned up. A failed-job retry was requested without changing code, disabling a check or bypassing the download. All six jobs passed after the GitOps retry.

The retry [GitOps job 160342985756](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51862712502/job/160342985756) succeeded, restoring full 6/6 post-merge verification at the milestone merge commit.

The Helm job checked 16 SLO rules with eight synthetic scenarios, and the Ansible/air-gap job passed ten SRE reader/dashboard tests. See [the SRE guide](learn/11-site-reliability.md) and [incident runbook](SRE-INCIDENT-RUNBOOK.md).

The original workstation checkout was unavailable. Work was performed through the authenticated CorporateGuuu GitHub connector. Maven, Helm, OPA and Docker evidence is from GitHub Actions rather than this session's scratch directory.

## Milestone 13 verification at ebb6247

[PR #13](https://github.com/CorporateGuuu/devops-platform-lab/pull/13) merged with Fitzgerald's approval after [pre-merge CI 51874643149](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51874643149) passed all eight jobs. The main handoff-only GitOps timeout on run 51874596408 was resolved by a successful failed-job retry (7/7) before merging.

[Post-merge run 52163105320](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/52163105320): Maven, Helm, Terraform, GitOps, disaster recovery, platform engineering and progressive delivery passed. The Ansible/air-gap job failed resolving the Ansible Galaxy API at collection installation (HTTP 503) on the first attempt and first targeted retry. A second targeted retry was requested; no checks were bypassed and no Ansible changes were made. Seven post-merge jobs passed; Ansible Galaxy remained unavailable (HTTP 503) on the targeted retries. Do not describe the merge run as fully green.

The live progressive-delivery job passed 14 regression tests and six scenarios: healthy canary and healthy blue-green promoted to 100% green; budget hold, missing telemetry and both candidate-loss scenarios rolled back to 0% green and verified the stable service. The disposable cluster and image were removed. No production deployment or changes to real routing occurred. See the [progressive delivery guide](learn/13-progressive-delivery.md).

```bash
python -m unittest discover -s progressive_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p progressive-evidence
python -m progressive_lab --output progressive-evidence/rehearsal-01
```

The original workstation and local Docker/Maven/Helm/kind are not available here. Live integration evidence is from GitHub Actions rather than the scratch staging directory.

## Milestone 12 verification at a1c1d68

[PR #12](https://github.com/CorporateGuuu/devops-platform-lab/pull/12) merged with Fitzgerald's approval after all seven jobs passed in [pre-merge run 51863590938](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51863590938).
[Post-merge run 51873979509](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51873979509) passed all seven jobs: Maven, Helm, GitOps, Terraform, disaster recovery, Ansible/air-gap and platform engineering (including the actual generated service). Twelve Python tests, nine static scorecard categories and three Maven sample tests passed; both Helm candidate profiles, OPA and live non-root/read-only container API, health and Prometheus histogram checks passed. See [the learning guide](learn/12-platform-engineering.md).

The generator and tests ran in scratch staging, and live tool verification took place in GitHub Actions because the original workstation checkout and Docker/Maven/Helm are not available here. No production registry publishing, cluster deployment or external catalog registration was performed.

```bash
python -m unittest discover -s developer_platform/tests -v
mkdir -p developer-out
python -m developer_platform scaffold --service inquiry-service \
  --owner platform-team --tag 0123456789ab --output developer-out/inquiry
python -m developer_platform score developer-out/inquiry
(cd developer-out/inquiry && bash scripts/verify-service.sh)
```

Use a new output directory; full verification requires JDK 21, Maven, Helm, OPA, Docker and curl.

## Milestone 10 verification at a04386a

[PR #10](https://github.com/CorporateGuuu/devops-platform-lab/pull/10) was merged
with Fitzgerald's approval after all six jobs passed on [pre-merge run 51852232027](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51852232027).
Thirteen offline Python regression tests passed; the live recovery job
verified the pre-backup record, known loss of one post-backup record,
a successful new write and reconstruction of all three catalog products.

[Post-merge run 51853061127](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51853061127) passed disaster recovery, GitOps, Helm, Terraform and Ansible/air-gap. Main
recovery evidence (report artifact 17875250873):

| Measure | Lab target | Post-merge result |
|---|---:|---:|
| PostgreSQL backup-age RPO bound | 120s | 0.188s |
| PostgreSQL/API recovery | 180s | 10.701s |
| Elasticsearch recovery | 240s | 25.665s |
| Stateless catalog Deployment recreation | 240s | 11s |

The Maven aggregate job failed dependency resolution on both the original
attempt and the failed-job retry: Maven Central returned HTTP 429 for
existing search-service dependencies. No dependency version or test was
changed to suppress the error. That historical post-merge run was 5/6, not fully verified. The subsequent docs-only main [run 51853965322](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51853965322) passed all six jobs, including Maven, resolving the earlier rate-limit blocker at that later revision. The original workstation and local Docker/Maven/Helm were
unavailable in this session; live verification was through GitHub Actions.

For an isolated new recovery rehearsal with JDK 21, Maven, Docker Compose v2
and Python 3.12, run from root (use a new output directory each time):

```bash
mvn -B -ntp verify
python -m unittest discover -s recovery_lab/tests -v
python -m recovery_lab drill --output recovery-evidence/new-rehearsal
python -m recovery_lab verify recovery-evidence/new-rehearsal/backup
```

The drill cleans up its own Compose project and keeps its backup and report.
See [the recovery guide](learn/10-disaster-recovery.md) for operational limits.

## Earlier verification at 22498b7

PRs #5 through #8 passed their checks and merged in milestone order without conflicts. All five jobs passed on each post-merge main run, including the combined repo at [22498b7](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727250274). Earlier main runs were [#5](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727193706), [#6](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727219670) and [#7](https://github.com/CorporateGuuu/devops-platform-lab/actions/runs/51727235731).

- Maven verify passed all 41 tests with Docker. An offline Maven container without a Docker socket passed 34 and skipped 7 Testcontainers tests.
- All 42 Python tests, six OPA tests, four rendered profile checks and YAML lint passed. CycloneDX and Cosign checks passed, including rejection of an altered checksum manifest.
- The Angular 18 build and all four Chromium Playwright tests passed. The local k6 exercise completed 207 searches with no failed checks. The baseline, outage and recovery p95 values were 32.60, 54.50 and 37.72 ms. The fourth refresh was rejected while the circuit was open and recovery switched the alias.
- The disposable stack was removed. The workstation checkout was clean on main and matched origin/main. No PRs were open at that verification point.
- GitHub Actions warned about Node 20 action runtimes, and npm reported deprecated dependencies. Review upgrades in future maintenance. This verification did not include a production deployment or capacity assessment.

The original workstation kept logs under `/workspace/.lab/main-*.log`. Use the linked CI runs if those files are unavailable. Keep this tracked handoff current when a milestone merges so future threads can resume from GitHub alone.
