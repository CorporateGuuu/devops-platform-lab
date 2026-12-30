# DevOps Platform Lab

[![CI](https://github.com/CorporateGuuu/devops-platform-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CorporateGuuu/devops-platform-lab/actions/workflows/ci.yml) · [Contributing](CONTRIBUTING.md)

A working, end-to-end platform for Java microservices: aggregate Maven build, container images, Helm deployments to Kubernetes (EKS), infrastructure as code with Terraform and Ansible, a security-gated CI/CD pipeline, and tooling to move build dependencies onto a **disconnected (air-gapped) network**.

The application is small on purpose. The point is everything around it: how code gets built, scanned, packaged, provisioned for, deployed and promoted.

```
 request ──► catalog-service      browse what can be requested
         ├─► search-service       find catalog products by words and exact type
         └─► orchestrator-service validate ► pick best supplier ► task it ► report status
                    │
                    └── common (shared model + supplier-selection logic)
```

## What's inside

The Maven build covers the Java modules. Playwright exercises the portal against running services.

| Area | Path | What it shows |
|---|---|---|
| [Atlas request portal](docs/learn/06-angular.md) | `frontend/`, `compose.frontend.yaml` | Angular 18 catalog search, request submission, assignment tracking, API readiness and Playwright browser tests |
| Aggregate build | `pom.xml`, `common/`, `*-service/` | Maven multi-module build, parent POM version management, dependency-convergence enforcement, unit and integration tests |
| [Kafka event flow](docs/learn/03-kafka.md) | `orchestrator-service/`, `notification-service/`, `docker-compose.yml` | Optional transactional outbox, JSON `NeedTasked` events, a consumer that logs assignments, and real Kafka tests with Testcontainers |
| [Disaster recovery](docs/learn/10-disaster-recovery.md) | `recovery_lab/`, `compose.dr.yaml`, `scripts/test-gitops.sh` | Checksummed PostgreSQL logical backup and fresh restore, measured recovery objectives, Elasticsearch reconstruction and GitOps Deployment recreation |
| [Resilience](docs/learn/09-resilience.md) | `search-service/`, `load/search.js`, `scripts/check-resilience.sh` | Three additional tests for Resilience4j retry and circuit breaker behavior, k6 search checks before, during and after a real Compose outage |
| Persistence | `orchestrator-service/src/main/resources/db/migration/`, `NeedPersistencePostgresTest` | Spring Data JPA on PostgreSQL, schema owned by Flyway migrations (Hibernate only validates), Testcontainers integration test against real Postgres 16, `memory` profile (H2) for local runs, prod credentials from a Kubernetes Secret |
| [Kubernetes autoscaling and capacity](docs/learn/14-autoscaling-capacity.md) | `capacity_lab/` | Real Metrics Server/HPA scale-out and scale-in, bounded HTTP workload, resource reservations, PDB eviction refusal and recovery checks |
| [Progressive delivery](docs/learn/13-progressive-delivery.md) | `progressive_lab/` | Two disposable Helm releases, weighted loopback canary, blue-green cutover, fail-closed SRE fixture input, measured recovery and rollback |
| [Platform engineering](docs/learn/12-platform-engineering.md) | `developer_platform/` | Self-service service scaffolding, owner metadata, nine-category scorecard, generated verify-only CI and live container smoke |
| [Site reliability engineering](docs/learn/11-site-reliability.md) | `deploy/helm/platform-service/templates/slo-rule.yaml`, `deploy/observability/slo-rules.test.yaml`, `sre_lab/` | Request availability SLO, observed 30-day error budget, multi-window burn alerts, Grafana panels and a fail-closed read-only release-review signal |
| Observability | `deploy/helm/platform-service/templates/{servicemonitor,prometheusrule,dashboard}.yaml`, `files/grafana-dashboard.json`, `deploy/observability/` | Micrometer Prometheus endpoint with latency histograms and a business counter, OpenTelemetry tracing (OTLP export, trace IDs in every log line), ServiceMonitor, alert rules for 5xx rate / p95 latency / no targets, unit-tested with `promtool test rules` in CI, Grafana dashboard shipped as a ConfigMap |
| [Elasticsearch search](docs/learn/05-elasticsearch.md) | `search-service/`, `compose.search.yaml` | Ranked catalog search, exact filters, paginated results, snapshot rebuilds and alias switching. See the [Kinetica migration note](docs/KINETICA-MIGRATION.md). |
| [Security practice](docs/learn/08-security.md) | `security/`, `scripts/sign-build.sh`, `orchestrator-service/` | CycloneDX Java inventory, Cosign-signed JAR and inventory checksums, OPA checks on Helm output and scoped OAuth2 JWT access to needs in the prod profile. Local and dev demos remain open. |
| Containers | `Dockerfile` | One Dockerfile for every service, layered Spring Boot jars for cache-friendly builds, non-root, registry switchable for an internal mirror |
| Kubernetes | `deploy/helm/platform-service/` | One reusable chart: probes, rolling updates, HPA, PDB, NetworkPolicy, read-only root FS, IRSA-ready service accounts |
| [Python operations CLI](docs/learn/07-python.md) | `platform_lab/` | Check Deployment and pod health, replay kubectl JSON and generate Helm values from reviewed dev and prod profiles |
| Environments | `deploy/environments/{dev,prod}/` | Same image everywhere; only values differ per environment |
| [GitOps with Argo CD](docs/learn/04-gitops.md) | `deploy/argocd/`, `deploy/environments/`, `scripts/test-gitops.sh` | Four Helm Applications, scoped project, automatic dev drift repair, manual prod sync and a disposable kind test |
| CI/CD | `Jenkinsfile`, `.gitlab-ci.yml`, `.github/workflows/ci.yml` | Pipeline as code: build once, scan (deps, secrets, IaC, image), push, `helm --atomic` deploy, manual prod promotion |
| Incremental builds | `scripts/changed-modules.sh` | Rebuild only the modules a change touches (`mvn -pl … -am`), full build when shared code changes |
| Provisioning | `infra/terraform/` | VPC, EKS (managed nodes, KMS-encrypted secrets, OIDC/IRSA, managed add-ons), RDS PostgreSQL; `default_tags` for org-wide tagging |
| Configuration | `infra/ansible/` | Idempotent server baseline role: SSH hardening, sysctl, auditd, time sync, banner |
| Air gap | `airgap/` | Manifest → diff → bundle → verify → import flow for Maven artifacts and container images, with SHA-256 verification |

## Run it

```bash
mvn verify                                   # build + all tests (aggregate build)

docker build --build-arg MODULE=orchestrator-service -t orchestrator-service:dev .
docker run -p 8080:8080 orchestrator-service:dev

curl -s -X POST localhost:8080/api/needs -H 'Content-Type: application/json' \
  -d '{"requester":"analyst-1","productType":"imagery","region":"east","priority":2}'
# -> {"status":"TASKED","supplier":"bravo",...}
```

By default the orchestrator runs with the `memory` profile (in-memory H2, same Flyway migrations, data gone on restart). To persist to PostgreSQL:

```bash
docker network create lab
docker run -d --name pg --network lab -e POSTGRES_DB=platformlab -e POSTGRES_USER=platformlab \
  -e POSTGRES_PASSWORD=localdev postgres:16-alpine
docker run -p 8080:8080 --network lab -e SPRING_PROFILES_ACTIVE=postgres \
  -e DB_URL=jdbc:postgresql://pg:5432/platformlab -e DB_USERNAME=platformlab -e DB_PASSWORD=localdev \
  orchestrator-service:dev
curl -s 'localhost:8080/api/needs?region=east&status=TASKED'   # filter the status board
```

Metrics and tracing:

```bash
curl -s localhost:8080/actuator/prometheus | grep -E '^needs_submitted|http_server_requests_seconds_count'
docker logs <container> | grep NeedController     # [traceId-spanId] on every line
scripts/check-alert-rules.sh                       # promtool: alert rules parse and fire on test data
```

The Postgres integration test (`NeedPersistencePostgresTest`) starts its own container with Testcontainers. Without Docker it is skipped, not failed; CI always runs it, plus a smoke test that restarts the service and checks the data is still there.

### Practice the Kafka flow

After the Maven build, run `docker compose up -d --wait kafka`. Start the notification worker and the orchestrator in separate terminals. Stop any existing orchestrator on the same port first.

```bash
java -jar notification-service/target/notification-service.jar
ORCHESTRATOR_KAFKA_ENABLED=true java -jar orchestrator-service/target/orchestrator-service.jar
```

Repeat the POST above and match the returned ID with the worker’s assignment log. Kafka publishing defaults to off. The [walkthrough](docs/learn/03-kafka.md) explains retries and duplicate delivery. The Kafka tests skip without Docker, and GitHub Actions requires them to run. Stop both Java processes and run `docker compose down` to finish.

### Deployment

Deploy to any cluster (kind, minikube or EKS):

```bash
helm upgrade --install orchestrator-service deploy/helm/platform-service \
  -f deploy/environments/dev/orchestrator-service.yaml \
  --set image.registry=<your-registry> --set image.tag=<tag> --atomic --wait
```

Provision AWS (costs money; destroy when done):

```bash
cd infra/terraform/envs/dev
cp backend.hcl.example backend.hcl   # fill in your state bucket
terraform init -backend-config=backend.hcl
terraform plan -out tfplan && terraform apply tfplan
```

## Check Kubernetes health and generate Helm values

Run from the repo root with Python 3.12, PyYAML, pytest and Helm 3. The first two commands work offline. The last requires kubectl and the running GitOps lab.

```bash
python -m pytest -q platform_lab/tests
python -m platform_lab values --service catalog-service --env dev --tag "$(git rev-parse --short=12 HEAD)" --replicas 2
python -m platform_lab health --context kind-gitops-lab -n gitops-dev --service catalog-service --json
```

The [Python guide](docs/learn/07-python.md) covers the exit codes, offline input, scaling controls and how to preview the generated YAML. Neither command changes the cluster.

## Practice GitOps

Argo CD tracks the catalog and orchestrator in `gitops-dev` and `gitops-prod`. The existing direct Helm examples use separate namespaces. With Helm 3, PyYAML and pytest installed, run `python -m pytest -q deploy/argocd/tests` to validate the policies and render all four Applications.

Follow [04 · GitOps](docs/learn/04-gitops.md) to run the kind smoke test, practice promotion and recover from drift. The lab loads images locally. It does not publish images or deploy to a shared cluster.

## The air-gap flow

```
LOW SIDE (internet)                                HIGH SIDE (disconnected)
mvn -Dmaven.repo.local=airgap/out/m2 \
    dependency:go-offline verify
airgap_bundle.py manifest  ─► manifest.json
airgap_bundle.py diff      ─► only what's missing   (have.json exported from high-side Nexus)
airgap_bundle.py bundle    ─► bundle.tar.gz  ══ transfer ══►  airgap_bundle.py verify   (SHA-256, every file)
                                                              import-to-nexus.sh        (only if verify passes)
```

Builds on the high side use `airgap/maven/settings-airgap.xml`, which mirrors **every** repository to the internal Nexus so nothing ever reaches for the internet. Container images follow the same path via `airgap/images.txt` and `skopeo`.

## Search the product catalog

After `mvn -B -ntp verify`, run the local stack with Docker Compose v2. The smoke test uses Bash, curl and jq.

```bash
docker compose -f compose.search.yaml up -d --build
scripts/check-search.sh
curl -fsS 'localhost:18082/api/search?q=overhead&type=imagery'
docker compose -f compose.search.yaml down -v
```

The [search walkthrough](docs/learn/05-elasticsearch.md) explains how to refresh the index, inspect the active alias and diagnose missing results. Keep this unauthenticated practice stack local. Cleanup removes its disposable data.

## Run the Angular portal

After the Maven build, use Node.js 22 and Docker Compose v2 from the repository root. The overlay reuses the search stack and adds the orchestrator and the NGINX portal.

```bash
npm --prefix frontend ci
npm --prefix frontend run build
export COMPOSE_FILE=compose.search.yaml:compose.frontend.yaml
docker compose up -d --build
scripts/check-search.sh
```

Open `http://localhost:4200` and try searching for “overhead”. With Chrome installed, run `npm --prefix frontend test`. The [Angular guide](docs/learn/06-angular.md) covers the request flow and local development. This practice setup has shared history and no login. Use sample data. To remove the disposable stack, run `docker compose down -v` in the same shell and then `unset COMPOSE_FILE`.

## Practice disaster recovery

Run from the repo root with JDK 21, Maven, Python 3.12 and Docker Compose v2.
The drill creates a unique disposable project with loopback ports. It does not use
the regular Compose stack or a cluster.

```bash
mvn -B -ntp verify
python -m unittest discover -s recovery_lab/tests -v
python -m recovery_lab drill --output recovery-evidence/first-drill
python -m recovery_lab verify recovery-evidence/first-drill/backup
```

The report records a conservative backup-age bound, measured application and
search recovery times, a known post-backup lost record, and rebuilt catalog
coverage. The archive is retained locally; CI uploads only the report.
[The recovery guide](docs/learn/10-disaster-recovery.md) explains isolated
manual backups and restores, the separate kind deployment loss exercise,
objectives, and production limitations. Never point this exercise at live data.

## Practice site reliability engineering

From the repo root, with Helm, yq, promtool (2.54.1 in CI) and Python 3.12:

```bash
scripts/check-alert-rules.sh
python -m unittest discover -s sre_lab/tests -v
```

The chart ships a dedicated request availability SLO PrometheusRule for
monitoring-enabled environments. The synthetic scenarios prove healthy
traffic, counter resets, budget consumption, multi-window burn conditions,
recovery and the absence of a signal when no requests are observed. The
Python reader checks the recorded gate using a local Prometheus port-forward:

```bash
python -m sre_lab --service catalog-service --namespace lab
```

The namespace must match the installed chart and the monitoring system must
already be available. Exit 0 is a favorable SLO review signal, 1 is hold,
and 2 is unknown. This does not deploy or authorize a release. See the
[learning guide](docs/learn/11-site-reliability.md) and
[incident runbook](docs/SRE-INCIDENT-RUNBOOK.md) for scope, targets and limitations.

## Practice platform engineering

Generate a fresh, isolated service kit with Python 3.12 from the repo root:

```bash
python -m unittest discover -s developer_platform/tests -v
mkdir -p developer-out
python -m developer_platform scaffold --service inquiry-service \
  --owner platform-team --tag 0123456789ab --output developer-out/inquiry
python -m developer_platform score developer-out/inquiry
(cd developer-out/inquiry && bash scripts/verify-service.sh)
```

The last command additionally requires Java 21, Maven, Helm, OPA, Docker
and curl. The kit has an owner record, synthetic API, telemetry, dev/prod
candidate profiles, tests and verify-only CI. A 9/9 static score is not a
live deployment, SLO measurement or production authorization. The generated
registry is deliberately invalid. See the [platform engineering guide](docs/learn/12-platform-engineering.md).

## Practice progressive delivery

With Python 3.12, JDK 21, Maven, Docker, kind, kubectl and Helm:

```bash
python -m unittest discover -s progressive_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p progressive-evidence
python -m progressive_lab --output progressive-evidence/rehearsal-01
```

The drill creates two Helm releases in a fresh disposable kind cluster
and exercises a local weighted gateway. It tests canary, blue-green,
candidate loss, stable restoration, and synthetic SRE hold or unknown
signals using the existing SRE reader. It records the actual request
counts, errors and p95 latency. This is not an ingress controller, actual
production promotion or a live 30-day SLO. See the
[progressive delivery guide](docs/learn/13-progressive-delivery.md).

## Practice Kubernetes autoscaling and capacity

With Python 3.12, JDK 21, Maven, Docker, kind, kubectl, Helm and curl:

```bash
python -m unittest discover -s capacity_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p capacity-evidence
python -m capacity_lab --output capacity-evidence/rehearsal-01
```

The exercise installs Metrics Server and two-to-four replica CPU HPA into
a fresh private kind cluster. It generates bounded in-cluster catalog GET
load, checks real scale-out, scale-in, a PDB-denied eviction and recovery,
and records reservation arithmetic and measured observations. It does not
touch a shared cluster, scale nodes or calculate actual cloud costs. See
the [capacity guide](docs/learn/14-autoscaling-capacity.md) for limitations.

## Practice Kubernetes multi-tenancy and runtime security

With Python 3.12, JDK 21, Maven, Docker, kind, kubectl and Helm:

```bash
python -m unittest discover -s tenant_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p tenant-evidence
python -m tenant_lab --output tenant-evidence/rehearsal-01
```

The rehearsal uses two synthetic tenant namespaces, real network-policy
enforcement, restricted service-account permissions, tokenless workloads,
quota/LimitRange and Restricted Pod Security admission. Only a randomly
named disposable kind cluster is touched. See the
[tenancy security guide](docs/learn/15-kubernetes-tenancy-security.md).

## Practice software supply chain security

With Python 3.12, JDK 21, Maven, Docker, Helm, Cosign 2.5.3 and Syft 1.31.0:

```bash
python -m unittest discover -s supply_chain_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
```

The disposable loopback registry exercise signs an actual OCI image and
SLSA v1 predicate, checks the container SBOM hash and image digest,
rejects altered release evidence and verifies the pinned Helm render
and live container readiness. See the [supply-chain guide](docs/learn/16-software-supply-chain-security.md).

### Kubernetes admission control and policy governance

The admission rehearsal uses native CEL policies and namespace-scoped
warn/deny bindings, consuming the exact OCI digest verified by the same
CI workflow. It exercises Pod and Deployment request admission, update
and ephemeral-container checks, and restricted governance permissions in
a disposable kind cluster. See the [admission guide](docs/learn/17-admission-policy-governance.md).

### Kubernetes workload identity and secrets rotation

A disposable kind rehearsal uses explicit Pod-bound, audience-specific
ServiceAccount tokens, TokenReview, real authenticated TLS API requests,
least-privilege RBAC, live Secret volume refresh and workload replacement.
Only non-sensitive check labels and timing evidence are retained.
See the [workload identity guide](docs/learn/18-workload-identity-secrets-rotation.md).

### Kubernetes service mesh and zero trust networking

A disposable Istio sidecar mesh shows permissive-to-strict mTLS,
certificate-derived ServiceAccount authorization, HTTP method/path and
spoofed-identity-header denials, and exact destination-side mutual TLS
telemetry. See the [service mesh guide](docs/learn/19-service-mesh-zero-trust-networking.md).

## Learning material

[Resume the workstation](docs/WORKSTATION-HANDOFF.md) for the eighteen completed milestones, verification results and commands to restart the lab.

- [`docs/THE-FULL-PICTURE.md`](docs/THE-FULL-PICTURE.md): how a large cleared program fits together, from one commit to production on a disconnected network
- [`docs/learn/`](docs/learn/): one plain-language guide per milestone (what it is, why, how it flows here, what breaks, how to say it), including [observability](docs/learn/02-observability.md) and [Kafka](docs/learn/03-kafka.md)
- [`docs/LAB-EXERCISES.md`](docs/LAB-EXERCISES.md): hands-on drills (break it, find it, fix it)
- [`docs/INTERVIEW-PLAYBOOK.md`](docs/INTERVIEW-PLAYBOOK.md): how each piece maps to common platform/DevOps interview questions
