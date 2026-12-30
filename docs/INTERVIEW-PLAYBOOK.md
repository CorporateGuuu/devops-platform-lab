# Interview Playbook

Common platform / DevOps / CI questions, with full answers tied to something in this repo you can show or walk through. Read them out loud until they sound like you.

---

### "Walk me through how a code change gets to production."

"A developer merges to main. The pipeline builds every module with Maven once and runs the tests. Then it runs three scans in parallel: dependencies for known CVEs, the repo for leaked secrets, and the Helm chart and Terraform for misconfigurations. Anything high or critical fails the build. Next it builds one image per service, scans the image, and only then pushes it with an immutable tag, the commit SHA. It deploys that image to dev with `helm upgrade --atomic`, so if the pods never become ready Helm rolls back by itself. Promotion to prod is a manual approval, and it deploys the same image, not a rebuild. Only the values file changes per environment."

### "How have you sped up a slow pipeline?"

"Three things usually matter most. First, parallelize independent stages, like the scans. Second, cache: the local Maven repository between runs, and Docker layers. My Dockerfile splits the Spring Boot jar into layers so dependencies, which rarely change, are cached and only the small application layer is rebuilt. Third, build only what changed. My `changed-modules.sh` script finds the modules a change touches and runs `mvn -pl <modules> -am`, which also builds what they depend on, and it falls back to the full build when shared code like the parent POM or common library changes."

### "How would you handle dependencies on an air-gapped network?"

"Don't wait for developers to file tickets when the build breaks. Generate the list from the build itself. On the connected side I resolve everything into a clean local repo with `dependency:go-offline`, then my tool writes a manifest with a SHA-256 for every artifact. I diff that against what the high-side repository already has, bundle only what's missing, and on the high side I verify every hash before anything is imported. If one file doesn't match, the whole bundle is rejected. Builds on the high side use a Maven settings file with a mirror of `*` to the internal Nexus, so nothing can even try to reach the internet. Container images go the same way with skopeo, tracked by digest."

### "Explain your Helm setup."

"One reusable chart for every Spring Boot service, so all services get the same standards: startup, liveness and readiness probes on the actuator endpoints, rolling updates with zero unavailable, a PodDisruptionBudget so node drains don't take a service down, an HPA, a default-deny NetworkPolicy, non-root with a read-only root filesystem, and a service account ready for IRSA. Each service and environment is just a small values file. Config changes roll the pods automatically because I put a checksum of the ConfigMap on the pod template."

### "How would you handle configuration drift with GitOps?"

“In my practice lab, I use Argo CD to compare the live cluster with Helm resources rendered from Git. I can demonstrate drift by scaling the dev catalog to two replicas. Git says one, so self-healing restores one. If two is the right number, I change the dev values in a PR. For production I review the same image tag and the rendered changes before a manual sync. If the release goes wrong, I revert the Git change, sync that revision and check that the pods are healthy.”

### "What's IRSA and why use it?"

"IAM Roles for Service Accounts. EKS has an OIDC provider, and you create an IAM role that trusts one specific Kubernetes service account. Only pods using that service account get those AWS permissions. The alternative is putting permissions on the node role, where every pod on that node gets them. In my Terraform, the EBS CSI driver gets its own IRSA role scoped to `kube-system:ebs-csi-controller-sa` and nothing else."

### "Terraform vs. custom provisioning code?"

"Custom SDK code works, but every new requirement is a code change, like adding a tag to every instance. In Terraform that's one line, `default_tags` on the provider. You also get a plan you can review before anything changes, state that tracks what exists, and locking so two people can't apply at once. To migrate from existing tooling, I'd bring existing resources under Terraform with `import` blocks, run both approaches side by side for one environment, compare the output, and retire the old code piece by piece."

### "How did you verify the frontend and backend work together?"

“In my practice lab I built an Angular 18 request portal with NGINX forwarding calls to Spring Boot services. I used Playwright to submit an imagery request, reload the browser and compare the saved request ID with the original response. I also tested a map request in a region with no supplier. The API returns 422 with a saved request ID, so the UI shows the outcome in history. That distinction helps prevent someone from submitting the same request twice.”

### "How would you approach moving a search workload from Kinetica to Elasticsearch?"

“In my practice lab, I indexed product descriptions in Elasticsearch and used an alias to switch readers after a successful bulk load. I tested that a partial failure leaves the previous results available. For a Kinetica migration, I’d first separate text search from spatial joins and analytics. I’d backfill with stable keys, catch up on updates and deletes, compare access controls, relevance, freshness and latency, then move a small share of traffic. I’d keep the original query path available for rollback. That migration is a design exercise in my lab.”

### "Where does Ansible fit if you have Terraform?"

"Terraform creates infrastructure; Ansible configures what's inside the servers. My baseline role hardens SSH, sets kernel network parameters, configures time sync, and enables auditd. It's idempotent, so running it again only changes what drifted. It passes `ansible-lint` on the production profile."

### "A pod is crashing. Walk me through it."

"`kubectl get pods` to see the state. `kubectl describe pod` for the events: image pull failures, failed probes, OOMKilled, scheduling problems. `kubectl logs --previous` for why the last container died. Then the usual causes: bad config or a missing secret, a probe that's too aggressive for startup time, which is why I use a startup probe for the JVM, or a memory limit that's too low. Exit code 137 with OOMKilled is a memory limit."

### "What have you automated with Python for Kubernetes?"

“In my practice lab I wrote a read-only health check around kubectl. A pod can be running while it fails readiness, and old replicas can serve traffic while a new rollout is stuck. I check both the Deployment and the pods. I report different exit codes for unhealthy workloads and failures to read the cluster. I also wrote a Helm values generator that preserves the environment settings and rejects fixed replica overrides when the autoscaler owns scaling. I use pytest with Helm to verify the manifests and a disposable kind cluster to exercise the live health command.”

### "How do you approach an EKS upgrade?"

"One minor version at a time. Check for deprecated APIs in our manifests and charts first. Upgrade the control plane, then the node groups, which replace nodes one at a time behind PodDisruptionBudgets so services stay up, then the managed add-ons. In my Terraform the version is a variable, so the upgrade is a reviewed one-line change with a plan."

### "How did you test recovery from a dependency outage?"

“In my practice lab I stopped the catalog container while search still had a usable index. I retried only the catalog GET, once, and counted the final result toward a Resilience4j circuit breaker. After three failed refreshes I verified the next one was rejected without another call. I used k6 to check the actual product and p95 latency during the outage. After restarting the catalog I confirmed a successful probe, a new index behind the alias and correct search results. That last check mattered because a fast search could still be reading old data.”

### "How do you secure a pipeline?"

"Scan early and gate on severity: dependencies, secrets, IaC config and the final image. Build images without privileged Docker; my Jenkinsfile uses Kaniko in a pod. Credentials come from the CI secret store, never from files in the repo; the database password is generated and rotated in Secrets Manager by RDS, so it never touches code or Terraform state. And every artifact is immutable and traceable to a commit."

### "How do you manage database schema changes for a service?"

"In my lab the orchestrator service stores needs in PostgreSQL through Spring Data JPA, but Hibernate doesn't create the schema. Flyway does, from versioned SQL files in the repo, and Hibernate runs with `ddl-auto: validate`, so if someone adds a field to an entity without a migration, the service refuses to start in the build instead of failing in production. Migrations are applied in order, recorded in `flyway_schema_history`, and never edited once applied; a change is always a new version, and Flyway rejects a checksum mismatch. I put the important rules in the database too, like a `CHECK` constraint on priority, so data stays valid even if something bypasses the API. For testing, I use Testcontainers to start a real Postgres 16 and run the same migrations, because an in-memory database can hide dialect differences. That test skips cleanly on a laptop without Docker and always runs in CI, and CI also restarts the container to prove the data survives. Locally there's a `memory` profile with H2 so nobody needs a database to run it. In Kubernetes the credentials come from a Secret, which on AWS would be synced from the Secrets Manager secret that RDS manages, so no password is ever in the repo or the image. With several replicas, Flyway takes a lock on its history table, so only one pod runs a migration at a time, and I keep migrations backward compatible, adding columns before code depends on them, so a rolling update can run old and new pods side by side."

### "How do you monitor your services? What do you alert on?"

"I make monitoring part of the platform, not something each team adds later. In my lab, each HTTP service gets Micrometer with the Prometheus registry and OpenTelemetry tracing from the build, and the shared Helm chart ships the monitoring next to the deployment: a ServiceMonitor so the Prometheus Operator scrapes `/actuator/prometheus`, a NetworkPolicy rule that lets the monitoring namespace in, because with default-deny ingress Prometheus would otherwise be blocked and the service would look down, a PrometheusRule, and a Grafana dashboard as a ConfigMap the Grafana sidecar loads. I alert on symptoms users feel: 5xx ratio over five minutes, and p95 latency computed with `histogram_quantile` over buckets summed across pods, since you can't average percentiles from separate pods. The third alert is 'Prometheus can't see any pod', with `absent()` so it still fires when every pod is gone. Each alert has a `for:` window so a single blip doesn't page anyone, and the thresholds are Helm values, tighter in prod. The rules are unit-tested in CI with `promtool test rules` against the rendered chart: I feed it fake metric series and assert which alerts fire and which stay quiet, including that health-check failures don't count as user errors. For tracing, every request gets a W3C trace ID that Spring writes into every log line, so from an alert I can open a slow trace and then search the logs for exactly that request. Prod samples 10% of traces to control cost, and exporting is asynchronous, so a collector outage never affects requests. I also keep metric labels bounded, outcome and supplier rather than free-text input, because one unbounded label can take Prometheus down."

### "What happens if a downstream service goes offline?"

“In my practice lab I separated supplier assignment from notification. I save the need and an outbox row together. If Kafka is offline, the row stays in the database for another attempt. If the notification worker is offline, Kafka keeps the event and I can measure how far behind the worker is by checking consumer lag. When it comes back, I compare the need ID in its log with the API response. A crash between acknowledgement and deleting the row can produce a duplicate, so I’d use the need ID as an idempotency key before sending real notifications.”

---

### How do you check what ships and who can use it?

“In my practice lab I generated a CycloneDX inventory and signed a checksum list covering it and the service JARs. I changed a copy and watched Cosign reject it. I also used OPA to stop a writable root filesystem in CI. At request time I checked the token signature, issuer, audience and expiry, then required different scopes for reading and submitting needs. I tested both 401 and 403 responses. My signing key lasted one build, so I’d require a trusted release identity before relying on that signature across environments.”

---

**Keep it honest.** This repo is a lab you built to practice. When you talk about it, say so: "I built a lab that mirrors this setup so I could practice it end to end." Interviewers respect that more than a vague claim.

### "How do you plan and prove disaster recovery?"

> I start with what the business can afford to lose (RPO) and how long
> the service can be unavailable (RTO). In my practice lab I took a
> PostgreSQL custom-format logical dump and a SHA-256 manifest, restored
> it into a separate empty database, then verified the original assignment
> through the actual API and submitted a new one. A known write after
> the dump was absent, which illustrates the recovery point rather than
> pretending a backup guarantees zero loss. I measured time through
> verified service recovery. I also rebuilt the derived Elasticsearch
> snapshot from the authoritative catalog and rehearsed stateless Deployment
> recreation with Argo CD in kind. For a real program I'd validate encrypted,
> isolated retention, point-in-time recovery, disaster failover and external
> event reconciliation with the data owners. I'd report the actual drill
> results and gaps rather than promise production recovery from a local test.

See [disaster recovery](learn/10-disaster-recovery.md).

### "How do you use SLOs and error budgets to make release decisions?"

> An SLI is a measured behavior, an SLO is an internal reliability target and
> an SLA is a business commitment. In my practice lab I counted instrumented
> API responses, treated 5xx as availability errors and defined a 99.9%
> request SLO over observed samples in a 30-day window. A 0.1% allowance
> makes a 2% error rate a 20x burn. I implemented both a 1h/5m fast and a
> 6h/30m slow signal so a bad historical window alone doesn't page people.
> I used Prometheus rule tests to prove healthy, burning, recovered, reset
> and unknown cases, and a read-only CLI to hold review if the observed
> budget was exhausted, burn active or telemetry missing. I would pair this
> with synthetic end-to-end checks, verify full retention and negotiate the
> error-budget policy with the actual service owners before making it a
> production release gate. I would not call my lab's target an SLA.

See [site reliability engineering](learn/11-site-reliability.md).


### "How would you onboard a new service to an internal developer platform?"

> I'd turn the supported path into a self-service capability rather than
> asking each team to copy an old repository. In my practice lab a CLI takes
> a service name, owner and revision and generates an independent Spring Boot
> kit with the shared Maven, hardened Docker, Helm, policy and SLO baseline.
> A scorecard checks nine onboarding categories and a generated pipeline
> validates the actual build, tests, Helm manifests, OPA and live container.
> I'd track adoption and developer feedback and maintain versioned templates.
> A static score is not a security certification, and deployment requires an
> approved release path, real identity, registry, infrastructure and monitoring.

See [platform engineering](learn/12-platform-engineering.md).


### "How do you reduce risk when releasing a new service version?"

> I use canary when I want to limit exposure and gradually gather evidence,
> or blue-green when capacity supports two slots and a reviewed cutover.
> In my practice lab I installed two releases of a catalog service in
> isolated kind, used a loopback weighted gateway for 10%, 25%, 100% traffic,
> and checked actual API responses, attribution, error counts and latency.
> The blue-green path previews green before switching all traffic. I wired
> the existing SRE reader to synthetic hold and missing-signal cases and
> simulated candidate loss. Rollback returned traffic to blue and verified
> recovery instead of assuming the switch worked. In a real program I'd
> require separate approved image revisions, a durable rollout controller,
> version-specific production metrics, reviewed database compatibility and
> Git-reconciled rollback. The lab does not prove production readiness.

See [progressive delivery](learn/13-progressive-delivery.md).


### "How do you scale Kubernetes workloads without wasting capacity?"

> I set realistic resource requests and limits first because CPU HPA
> utilization is measured relative to requests. In the lab I used real
> Metrics Server and an HPA with a bounded replica range, load Job and
> scale-down stabilization window, observed scale-out and idle recovery
> and tested the PDB using an actual denied voluntary eviction. I compared
> reserved resources at minimum and maximum, but do not claim actual cloud
> savings from a kind drill. In a real program I'd tune using SLOs, review
> throttling and OOM risk, measure node capacity, quotas and cluster
> autoscaling and estimate cost with actual provider rates. I would not
> bypass disruption protection or treat missing metrics as healthy.

See [Kubernetes capacity management](learn/14-autoscaling-capacity.md).


### "How do you isolate workloads on a shared Kubernetes cluster?"

> Namespaces are organizational units, not security boundaries by themselves.
> I combine NetworkPolicy with CNI enforcement, namespaced least-privilege
> RBAC and tokenless workloads, asymmetric quota/LimitRange enforcement,
> and Restricted Pod Security Admission. My lab uses real positive HTTP
> controls before asserting cross-tenant denial, actual impersonated API
> authorization and server-side dry-run admission refusals. I distinguish
> control-plane access, data-plane traffic and resource reservation.
> Untrusted tenants may require separate clusters and a fuller threat model.

See [Kubernetes multi-tenancy and runtime security](learn/15-kubernetes-tenancy-security.md).


### "How do you secure the software supply chain?"

> Separate package inventory, cryptographic artifact identity and build
> provenance. My lab scans the actual image with Syft, signs the OCI digest
> and attaches a SLSA v1 predicate, then verifies the signature and expected
> source, dependency and SBOM digests. A retagged unsigned image, wrong key,
> mismatched evidence or malformed digest fails the release gate. The
> approved digest is pinned in Helm and the actual catalog container must
> start healthy. In production, I would anchor the trust outside the build,
> use controlled builders and signing identity, enforce admission and
> manage vulnerability remediation. The lab does not establish a SLSA level.

See [software supply chain security](learn/16-software-supply-chain-security.md).

### "How do you govern Kubernetes admission and release approval?"

> I separate workload authorization from admission. The API server uses
> native CEL policy and targeted namespace bindings to warn before
> enforcing an exact approved OCI digest. The lab uses the same workflow's
> verified supply-chain report, tests Pods and Deployment templates,
> including updates and the ephemeralcontainers subresource, and checks
> the developer cannot alter policy scope. The API rehearsal does not
> replace independent cryptographic verification, runtime readiness,
> audit collection or production change control.

See [admission policy governance](learn/17-admission-policy-governance.md).

### "How do you control workload credentials and Secret rotation?"

> I separate human authorization from workload identity. A service account
> gets explicit audience- and Pod-bound projected tokens; least-privilege
> RBAC restricts real API access. I test TokenReview, an unrelated audience,
> actual 401 versus 403 responses, and invalidation when a Pod is removed.
> Mounted Secret values update eventually while environment snapshots
> require replacement. I report check labels and timing, not credentials,
> and distinguish this isolated rehearsal from production cloud identity
> and upstream secret-issuer rotation.

See [workload identity and secrets rotation](learn/18-workload-identity-secrets-rotation.md).

### "How do you enforce zero trust between Kubernetes services?"

> A service mesh can authenticate workloads and encrypt proxy-to-proxy
> communication with mTLS, but authentication alone does not authorize
> every request. I use a scoped Istio authorization rule that matches
> the certificate-derived ServiceAccount principal, method and path.
> I verify positive controls, strict plaintext refusals, RBAC 403s and
> exact destination mutual TLS metrics. I keep network and admission
> policy, user authentication, ingress/egress and production operations
> separate rather than claim a sidecar alone solves zero trust.

See [service mesh and zero trust](learn/19-service-mesh-zero-trust-networking.md).
