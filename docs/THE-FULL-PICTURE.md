# The Full Picture

How a large cleared software program actually fits together, from a developer's laptop to a running service on a disconnected network. Every piece links to the place in this repo where you can see it working.

Read it top to bottom once. After that, each section stands on its own.

---

## 1. The shape of a big program

A program like a geospatial intelligence platform is not one app. It's dozens of services (often 50 to 100) built by 100+ developers split into teams:

| Team type | What they own | In this repo |
|---|---|---|
| UI | What analysts click on | [Angular 18 request portal](learn/06-angular.md) in `frontend/` |
| Needs entry | Taking a request in and validating it | `orchestrator-service` → `POST /api/needs` |
| Supplier orchestration | Deciding *who* fulfils a request and tasking them | `common/SupplierSelector`, `NeedController` |
| Catalog / research | What can be requested | `catalog-service` |
| Analytics / search | Finding and analysing data (Elasticsearch, Kinetica) | [search-service](learn/05-elasticsearch.md) and [Kinetica migration planning](KINETICA-MIGRATION.md) |
| **Framework / platform teams** | Everything below: builds, pipelines, clusters, databases, automation | almost everything else in this repo |

The platform teams (CI, automation, databases, DevSecOps) are the ones you'd be on. Your "customers" are the other 150 developers. If the pipeline is slow or a cluster is broken, nobody ships.

**Think of it like this:** the app teams build the cars. The platform team builds and runs the factory and the roads.

---

## From the browser to a supplier

Atlas gives an analyst one place to browse, search, submit and track requests. NGINX serves the Angular bundle and routes the browser’s API calls. Catalog supplies the product cards. Search looks up descriptions in Elasticsearch. The orchestrator validates the request and saves the assignment decision. The browser shows that decision and can retrieve the same ID after a reload.

The [Angular walkthrough](learn/06-angular.md) shows how to trace this path. The local Compose exercise uses H2 and leaves Kafka off by default. It runs independently of the Argo CD deployment exercise.

---

## 2. One change, start to finish

Here's what happens when a developer changes one line in the orchestrator. Follow the numbers, because this is the answer to "walk me through how code gets to production."

```
 developer laptop
   │ 1. git push
   ▼
 Git (GitLab / GitHub)
   │ 2. pipeline starts (Jenkinsfile / .gitlab-ci.yml)
   ▼
 BUILD ── Maven aggregate build: parent pom builds every module in the right order
   │       only changed modules on a PR (scripts/changed-modules.sh, mvn -pl … -am)
   ▼
 TEST ─── unit + integration tests (13+ in this repo)
   ▼
 SCAN ─── dependencies (CVEs), secrets, Helm/Terraform misconfig, the image itself
   │       high/critical = build fails
   ▼
 PACKAGE  one image per service, tagged with the commit SHA (Dockerfile, Kaniko)
   ▼
 REGISTRY internal registry (on a disconnected network: Nexus/Harbor mirror)
   ▼
 DEPLOY DEV  helm upgrade --atomic → if pods don't get healthy, auto-rollback
   ▼
 APPROVAL    a human clicks "promote"
   ▼
 DEPLOY PROD same image, different values file (deploy/environments/prod/)
   ▼
 OBSERVE    Prometheus scrapes /actuator/prometheus, alerts fire on 5xx rate / p95 latency /
            no pods up, Grafana shows it, traces show where a slow request spent its time
```

The three ideas that matter most:
1. **Build once, deploy the same thing everywhere.** Prod runs the exact image dev tested. Only config changes.
2. **Everything is automated and gated.** No one hand-copies jars to servers.
3. **Every deploy can undo itself.** `--atomic` plus health probes means a bad release rolls itself back.

---

## 3. The aggregate build (what "Maven aggregate build" means)

In the interview, the team described building many Java apps together. That's a **multi-module Maven build**:

- `pom.xml` at the top is the **parent**. It lists the modules and pins every library version in one place.
- `common/` is shared code. All three services depend on it.
- Maven figures out the order: build `common` first, then the services that use it.

Why it matters on a big program: if 80 apps each pick their own library versions, you get conflicts and security holes everywhere. One parent pom = one place to upgrade a library for everyone. The **enforcer plugin** in our parent pom fails the build if two libraries pull in conflicting versions (`dependencyConvergence`).

The catch: building all 80 apps on every change is slow. So on a pull request we build **only what changed plus what depends on it**: `mvn -pl catalog-service -am`. Change `common/` and everything rebuilds, because everything uses it. See `scripts/changed-modules.sh`.

---

## Security checks along the way

A dependency advisory starts with the CycloneDX inventory. Cosign verifies the signed list of inventory and JAR hashes. OPA inspects the Helm Deployment before rollout. Once the orchestrator runs with the JWT profile, Spring checks each caller’s access token and scope. A passing build grants nobody permission to submit a need.

The [security guide](learn/08-security.md) shows where each check runs and explains the limits of a temporary signing key and CI-only policy enforcement.

---

## 4. The air gap (why dependencies are the hard part)

On a classified network there's **no internet**. Maven normally downloads libraries from Maven Central. On the high side it can't.

So the question from the interview ("how did you get dependencies onto the network?") is really: *how do you move exactly the right files across, safely, without breaking builds?*

The flow in `airgap/`:
1. **Low side (internet):** run the build so Maven downloads everything into a clean folder.
2. **Manifest:** list every file with its SHA-256 fingerprint.
3. **Diff:** compare against what the high-side Nexus already has. Only move what's missing.
4. **Bundle → transfer** (approved media / cross-domain process).
5. **Verify:** recompute every fingerprint on the high side. One mismatch = reject the whole bundle.
6. **Import** into Nexus. Builds use `settings-airgap.xml`, which points *every* download at Nexus, so nothing even tries the internet.

Same for container images, using `skopeo` and digests.

**Why the fingerprints matter:** a file that changed in transit (corruption or tampering) gets caught before it ever reaches a build.

---

## 5. Kubernetes, Helm, Rancher, EKS: who does what

| Thing | Plain meaning |
|---|---|
| **Container (Docker)** | The app plus everything it needs, sealed in a box that runs the same everywhere |
| **Kubernetes** | The system that runs hundreds of those boxes, restarts them when they die and spreads them across servers |
| **EKS** | Amazon's hosted Kubernetes. Amazon runs the control plane; you run the worker nodes. Built here with `infra/terraform/modules/eks` |
| **Rancher** | A management layer on top of many Kubernetes clusters: one screen to manage dev, test and prod clusters |
| **Helm** | A templating tool: one chart, many services. `deploy/helm/platform-service` is used by the catalog and orchestrator, with a small values file per service |

What our Helm chart gives every service, automatically:
- **Probes:** startup (JVM is slow to boot), readiness (only get traffic when ready), liveness (restart if hung).
- **Rolling update with zero unavailable:** new pods come up before old ones go down.
- **PodDisruptionBudget:** when nodes are drained for patching, at least one pod stays up.
- **HPA:** scale out when CPU is high.
- **NetworkPolicy:** pods can only be called from where we allow.
- **Non-root, read-only filesystem:** a compromised app can't do much.

This is what "baseline Kubernetes configuration" meant in the automation-team description: making sure every one of the 80 apps gets these defaults without each team reinventing them.

---

## 5a. Who keeps the deployment in sync?

Section 2 follows the direct Helm pipeline. In the [GitOps exercise](learn/04-gitops.md), CI checks the build and a reviewer approves an image tag in Git. Argo CD runs inside the cluster and repeatedly compares the rendered Helm resources with live Kubernetes objects. This lets the platform team see when a manual change has taken a service away from its reviewed configuration.

The lab isolates the two approaches. Argo CD automatically repairs drift in `gitops-dev` and waits for a manual sync in `gitops-prod`. The project and four Application definitions live in `deploy/argocd/`. For a rollback, revert the release change in Git and verify both sync status and workload health.

---

## 5b. How the platform team checks a rollout

Before a release, `python -m platform_lab values` reads the same environment profile used by Argo CD and prints a candidate values file. Helm can render it for review. The production orchestrator keeps its database Secret references and its autoscaler controls the replica count.

After a release, `python -m platform_lab health` checks whether the Kubernetes controller has seen the desired revision and whether the matching pods are ready. A completed rollout still needs an application smoke test. The [Python guide](learn/07-python.md) explains how to distinguish unhealthy workloads from permission failures and replay a saved observation offline.

---

## 6. Terraform vs. Ansible vs. "Java SDK provisioning code"

The interview mentioned moving away from custom Java code that creates AWS resources. Here's why teams do that:

| | Custom SDK code | Terraform | Ansible |
|---|---|---|---|
| Job | Create cloud resources by calling AWS APIs in Java | Create cloud resources from declared config | Configure what's *inside* servers |
| See changes before applying | No | Yes, `terraform plan` | Yes, `--check` |
| Knows what already exists | Only if you write that | Yes, the state file | Checks each time (idempotent) |
| Add a tag to everything | Code change, test, release | One line: `default_tags` | n/a |

Rule of thumb: **Terraform builds the house, Ansible furnishes the rooms.** See `infra/terraform/envs/dev/versions.tf` (`default_tags`) and `infra/ansible/roles/baseline`.

Migration plan you can say in an interview: import existing resources into Terraform, run both side by side in one environment, compare, then retire the old code piece by piece.

---

## 7. Databases (Oracle, Postgres)

Services need to remember things. The orchestrator now stores needs in **PostgreSQL**:
- **Spring Data JPA** maps Java objects to tables.
- **Flyway** applies versioned SQL migrations (`V1__…sql`, `V2__…sql`) in order, once each. Every environment's schema is built the same way, and you can see the history in git.
- In AWS the database is **RDS** (`infra/terraform/modules/rds`), with the password generated and rotated by AWS Secrets Manager, never written in code.

On a program with bare-metal Oracle and Postgres, the database team's work is the same idea: versioned schema changes, backups, and nobody hand-editing production tables.

---

## Search and the catalog

Someone who remembers the word “overhead” can use `search-service` to find the product type `imagery`, then request that type through the orchestrator. The catalog owns the product descriptions. Search keeps a separate snapshot in Elasticsearch. This lets people keep searching during a catalog outage, though results may be stale until the next successful rebuild.

The [search guide](learn/05-elasticsearch.md) follows the snapshot through a bulk write and an alias switch. The [Kinetica design note](KINETICA-MIGRATION.md) explains how to evaluate a move from SQL analytics to document search one workload at a time.

---

## 7a. Watching it run (observability)

Once code is in production, the question becomes "is it working, and if not, where?" The two HTTP services in the lab answer that the same way, because it's built into the shared chart rather than left to each team:

- **Metrics** (Micrometer → Prometheus): each pod serves numbers at `/actuator/prometheus`: request counts and latency buckets per endpoint and status, JVM memory, and one business number, `needs_submitted_total{outcome,supplier}`. Prometheus pulls them every 30 seconds.
- **Traces** (OpenTelemetry): each request gets a trace ID that is written into every log line and passed to the next service. A sample of traces is sent to a collector, so you can open one slow request and see which step was slow.
- **Alerts** (PrometheusRule): error rate, p95 latency, and "Prometheus can't see any pod". They're tested with `promtool` in CI like code.
- **Dashboards** (Grafana, from a ConfigMap): one per service per namespace, versioned in Git.

The platform team's part is the plumbing: the chart templates, the NetworkPolicy hole for the monitoring namespace, the label that makes Prometheus pick the ServiceMonitor up, sane default thresholds. App teams just get it. Full walkthrough: [`docs/learn/02-observability.md`](learn/02-observability.md).

---

## When a dependency stops answering

Catalog refresh and product search have different failure modes. Resilience4j limits repeated catalog calls during a refresh. The search endpoint keeps using the last published Elasticsearch snapshot. That buys availability at the cost of freshness. If Elasticsearch itself goes down, the snapshot cannot help.

The [resilience guide](learn/09-resilience.md) shows how to test both sides of that trade-off with k6 and how to prove that a refresh actually recovered.

---

## 7b. What happens after assignment (Kafka)

In this practice lab, the orchestrator can save a pending event with the assignment. After commit a worker sends `NeedTasked` to Kafka. The notification service reads it and logs the supplier and need ID. An unavailable broker leaves work in the database. An unavailable consumer leaves work in Kafka. That distinction tells you where to look when notifications are late.

The platform team would manage brokers, permissions and retention. Application teams agree on the event fields and how to handle duplicates. The [Kafka walkthrough](learn/03-kafka.md) uses one local broker and a console notification. The worker runs locally outside the HTTP services' Helm deployment.

---

## Disaster recovery and business continuity

A restart is not a restore. If the database storage disappears, the application
needs a separately retained copy of its authoritative records. Git can recover
the desired Kubernetes Deployment but not the database rows. Elasticsearch in
this lab is a derived read model: rebuild it from the catalog rather than
treating the search index as the system of record.

The [recovery exercise](learn/10-disaster-recovery.md) stops the original
PostgreSQL-backed API, checks a logical dump, restores it into a fresh database,
and verifies both an exact pre-backup record and a new write through the API.
A record submitted after the dump is deliberately absent. The exercise reports
the backup-age upper bound and time to verified recovery against lab targets.
It separately discards the disposable search volume and reconstructs the index.
The kind exercise deletes the stateless catalog Deployment and checks that
Argo CD creates a different, healthy Deployment from Git.

In a real program, business owners agree on recovery point and recovery time
objectives, backup frequency, encryption, retention, off-site copies, recovery
ordering, and how to reconcile external effects. Test restores against those
requirements; a successful backup command is not proof of recovery.

## Site reliability engineering: decide whether reliability is good enough

Monitoring tells us what is happening; SRE turns those observations into
a target and an operating decision. The [SRE guide](learn/11-site-reliability.md)
defines an illustrative 99.9% request availability objective over the last
30 days. Its error budget is 0.1% of observed requests, so the system compares
the share of HTTP 5xx responses with that allowance. Multi-window alerts
require both a long and short window: a continuing fast burn or a slower
sustained burn deserves attention, while an old incident that has ended
should not keep paging the team. An exhausted budget can still require a
release hold after the burn stops.

The shared chart publishes the recording rules and Grafana panels. The
read-only `python -m sre_lab` command checks a fresh recorded release-review
signal through a local Prometheus port-forward; it never deploys. No observed
traffic is unknown, not perfect reliability. The [incident runbook](SRE-INCIDENT-RUNBOOK.md)
explains triage, mitigation, verification, and a blameless follow-up.
The service metric cannot see failures before requests reach the app or
prove full 30-day retention, so a real program needs end-to-end synthetic
checks, a reviewed objective and a documented release policy.

## Platform engineering: make the safe path the easy path

Platform engineering turns repeated setup work into a maintained internal
product. In this lab the self-service CLI takes service identity, team owner
and revision, then assembles an independently buildable kit using the common
Maven parent, non-root Dockerfile, Helm chart, policy and SLO templates.
It produces local catalog metadata, a runbook and a PR verification workflow.
A static scorecard checks onboarding expectations; the pipeline then proves
that the generated service builds, renders safely and responds in a real
container. The developer owns their application; the platform team owns its
baseline and support. A human still owns promotion decisions. This lab makes
no registry push or cluster mutation, and does not stand up a catalog server.
See [the golden-path exercise](learn/12-platform-engineering.md).

## Progressive delivery: control the exposure of a change

Canaries limit a candidate's exposure while observing its actual behavior;
blue-green keeps two complete slots and switches traffic after a preview.
The lab creates two independent Helm releases in an isolated kind cluster.
A deterministic loopback gateway moves from 10% to 25% to 100% green, or
switches after a direct green preview. It checks request counts, response
validity and latency and uses the existing SRE reader with a marked
synthetic signal. A candidate outage sends all new traffic back to blue
and verifies the stable response. A real program uses a durable rollout
controller integrated with Git desired state, approved image identities,
live per-version telemetry and a reviewed rollback strategy. See
[the progressive delivery guide](learn/13-progressive-delivery.md).

## Autoscaling and capacity: rightsize the service as demand changes

The HPA compares measured CPU utilization to the resource request and
scales a Deployment within declared replica bounds. In the lab real Metrics
Server feeds the Kubernetes controller, a bounded in-cluster HTTP workload
creates demand, and we verify ready replicas increase and return to the
minimum. We also submit a real Eviction API request that the PDB must refuse
at the minimum. The resource plan records CPU/memory reservations, not an
invoice or a capacity guarantee. A larger program adds realistic SLO/load
benchmarks, quotas, node autoscaling, cloud pricing and change approvals.
See [the capacity guide](learn/14-autoscaling-capacity.md).

## 8. How the work is planned (SAFe, PI planning, VersionOne)

- **Sprint:** a fixed block of work (on the program described, 3 weeks).
- **PI (Program Increment):** a group of sprints (often 4 to 5) planned together across all teams in **PI planning**, a big multi-day session where teams commit to what they'll deliver and map dependencies between teams.
- **SAFe** is the framework that defines all that. **VersionOne** (and Jira) are the tools that track it.

What it means for you day to day: your platform work shows up as stories other teams depend on ("CI team delivers the new pipeline template by sprint 3 so the UI team can onboard in sprint 4"). Hitting those dates matters as much as the code.

---

## 9. Your first 90 days on a platform team (what "you'll be learning" really means)

Nobody understands a 100-developer program on day one. Here's the order that makes it click faster:

1. **Week 1–2:** follow one change end to end, exactly like section 2. Ask someone to show you a real pipeline run and the repo it came from.
2. **Week 2–4:** map the environments: which clusters exist, what's dev/test/prod, where the registry and Nexus live, how things cross the air gap.
3. **Month 2:** own something small: one pipeline fix, one Helm default, one Terraform module.
4. **Month 3:** improve something measurable: build time, a flaky test, a manual step you automated.

If you can draw section 2 for *their* system on a whiteboard by day 30, you're ahead of most people.

---

## Where each piece lives

| You hear… | Look at… |
|---|---|
| "OCI signing / SBOM / SLSA provenance / digest verification" | `supply_chain_lab/`, [supply-chain security guide](learn/16-software-supply-chain-security.md) |
| "Kubernetes multi-tenancy / NetworkPolicy / RBAC / quota / Pod Security" | `tenant_lab/`, [tenant security guide](learn/15-kubernetes-tenancy-security.md) |
| "HPA / resources / capacity / PDB" | `capacity_lab/`, [capacity guide](learn/14-autoscaling-capacity.md) |
| "progressive delivery / canary / blue-green" | `progressive_lab/`, [delivery guide](learn/13-progressive-delivery.md) |
| "developer platform / golden path / scorecard" | `developer_platform/`, [platform engineering guide](learn/12-platform-engineering.md) |
| "aggregate build" | `pom.xml`, `scripts/changed-modules.sh` |
| "air-gapped / disconnected" | `airgap/`, `airgap/maven/settings-airgap.xml` |
| "Helm deployments / baseline config" | `deploy/helm/platform-service/` |
| "GitOps / Argo CD / drift" | `deploy/argocd/`, `scripts/test-gitops.sh`, [GitOps guide](learn/04-gitops.md) |
| "EKS" | `infra/terraform/modules/eks/` |
| "Terraform / Ansible refactor" | `infra/terraform/`, `infra/ansible/` |
| "CI / Jenkins / GitLab" | `Jenkinsfile`, `.gitlab-ci.yml`, `.github/workflows/ci.yml` |
| "Postgres / database team" | `orchestrator-service` (JPA + Flyway), `infra/terraform/modules/rds/` |
| "monitoring / observability / Prometheus / Grafana" | `templates/servicemonitor.yaml`, `templates/prometheusrule.yaml`, `files/grafana-dashboard.json`, `deploy/observability/`, `management:` in each `application.yml` |
| "tracing / OpenTelemetry" | `micrometer-tracing-bridge-otel` in the service POMs, `tracing:` in the chart values |
| "Kafka / consumer lag" | `docker-compose.yml`, `NeedTaskedOutbox.java`, `notification-service/`, [drill 12](LAB-EXERCISES.md#drill-12-catch-up-after-a-consumer-outage) |
| "supplier orchestration" | `common/SupplierSelector.java`, `NeedController.java` |

## Admission control: the release gate at the cluster boundary

The supply-chain pipeline verifies the immutable OCI release identity,
and native Kubernetes CEL admission controls whether a request using it
can reach stored workload state. Namespace-scoped bindings allow a
warn-first rollout and then Deny+Audit enforcement. A developer with
workload permissions cannot modify the namespace scope or binding.
This is an admission rehearsal using a trusted same-run CI report, not
an in-cluster signature verifier. See [Milestone 17](learn/17-admission-policy-governance.md)
and `admission_lab/`.

## Workload identity: credentials that belong to the workload

Admission determines whether a workload may exist; workload identity
determines how it authenticates after it starts. Explicit Pod-bound
ServiceAccount token audiences separate application identity from the API
server. Narrow RBAC permits only the required object. Rotated mounted
Secrets refresh eventually, while environment variables remain snapshots.
The disposable `identity_lab/` proves actual API responses, revocation
after Pod deletion and new credential consumption without logging secrets.
See [Milestone 18](learn/18-workload-identity-secrets-rotation.md).

## Service mesh: authenticate the connection, then authorize the operation

Admission governs objects and projected credentials authenticate API
requests. For service-to-service traffic the Istio sidecars establish
mutual TLS from workload identities. A scoped authorization policy
allows only an approved peer principal and GET /public. The
`mesh_lab/` exercise compares plaintext and mesh positives, strict
transport refusals, identity and HTTP denials, and destination telemetry.
See [Milestone 19](learn/19-service-mesh-zero-trust-networking.md).
