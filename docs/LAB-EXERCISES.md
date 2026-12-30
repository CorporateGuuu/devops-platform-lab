# Lab Exercises

Each drill is something that happens on real platform teams. Do it hands-on, then say the answer out loud in under a minute. That's the interview version.

You need: Docker, `kind` (or minikube), `kubectl`, `helm`, Java 21, Maven.

## Setup (once)

```bash
kind create cluster --name lab
mvn verify
for s in catalog-service orchestrator-service; do
  docker build --build-arg MODULE=$s -t local/$s:1 .
  kind load docker-image local/$s:1 --name lab
done
for s in catalog-service orchestrator-service; do
  helm upgrade --install $s deploy/helm/platform-service -n dev --create-namespace \
    -f deploy/environments/dev/$s.yaml --set image.registry=local --set image.tag=1 --wait
done
kubectl -n dev get pods
```

---

## Drill 1: ImagePullBackOff (the classic air-gap failure)

**Break it:** deploy a tag that doesn't exist.
```bash
helm upgrade orchestrator-service deploy/helm/platform-service -n dev \
  -f deploy/environments/dev/orchestrator-service.yaml --set image.registry=local --set image.tag=999
```
**Find it:** `kubectl -n dev get pods` → `ImagePullBackOff`. `kubectl -n dev describe pod <pod>` → Events show "not found".
**Fix it:** roll back with `helm rollback orchestrator-service -n dev`.
**Say it:** "On a disconnected network this usually means the image was never mirrored into the internal registry, or the chart still points at a public registry. I check the events, confirm the exact image reference, and check whether it exists in our registry before touching anything else."

## Drill 2: CrashLoopBackOff from bad config

**Break it:** give Spring an invalid config value.
```bash
helm upgrade orchestrator-service deploy/helm/platform-service -n dev \
  -f deploy/environments/dev/orchestrator-service.yaml --set image.registry=local --set image.tag=1 \
  --set springConfig.server.port=notaport
```
**Find it:** `kubectl -n dev logs <pod> --previous` shows why the last container died.
**Fix it:** `helm rollback`, then fix the values file.
**Say it:** "`describe` for events, `logs --previous` for why it died, then the usual suspects: bad config or missing secret, failing probes, or OOM kills."

## Drill 3: The pipeline saved you with `--atomic`

Repeat Drill 2 but add `--atomic --timeout 2m`. Helm waits, sees the pods never become ready, and rolls back on its own. Check `helm history orchestrator-service -n dev`.
**Say it:** "Every deploy in my pipelines is atomic, so a bad release can't sit half-deployed."

## GitOps drill. Repair a manual scale change

Use the [hands-on kind setup](learn/04-gitops.md#try-it) for this drill. The ordinary Helm setup above uses a different namespace. Confirm the context is `kind-gitops-lab` and the dev catalog is healthy.

In terminal A, watch the desired replica count.

```bash
kubectl -n gitops-dev get deployment catalog-service -w -o custom-columns=NAME:.metadata.name,DESIRED:.spec.replicas,READY:.status.readyReplicas
```

In terminal B, change the live Deployment without touching Git.

```bash
kubectl -n gitops-dev scale deployment/catalog-service --replicas=2
kubectl -n gitops-dev wait deployment/catalog-service --for=jsonpath='{.spec.replicas}'=1 --timeout=180s
kubectl -n argocd describe application catalog-service-dev
```

Expect the desired count to go from one to two and back to one. Check the sync events. If it stays at two, check the Application’s source revision, destination and `selfHeal` flag. The dev values disable autoscaling, so the HPA is not responsible. To keep two replicas, submit a PR changing `replicaCount` in `deploy/environments/dev/catalog-service.yaml`.

**Say it aloud.** “I changed live state and watched Argo CD bring it back to the reviewed value. For a lasting change I’d update Git.”

## Drill 4: OOMKilled

**Break it:** `--set resources.limits.memory=200Mi` (the JVM needs more).
**Find it:** `kubectl describe pod` → Last State: `OOMKilled`, exit code 137.
**Fix it:** raise the limit, or lower `-XX:MaxRAMPercentage` in the Dockerfile.
**Say it:** "Exit 137 plus OOMKilled means the container hit its memory limit. With Java I size the heap as a percentage of the container limit so it adapts instead of guessing."

## Security drill. Catch a writable container before rollout

Use Helm and OPA from the [security guide](learn/08-security.md). Run at the repo root. This changes only the rendered text flowing through the pipe.

```bash
scripts/check-policy.sh
helm template catalog-service deploy/helm/platform-service \
  -f deploy/environments/dev/catalog-service.yaml --show-only templates/deployment.yaml |
  sed 's/readOnlyRootFilesystem: true/readOnlyRootFilesystem: false/' |
  opa eval --stdin-input --data security/deployment.rego --format pretty --fail-defined 'data.platform.deny[_]'
echo "$?"
```

The clean check should pass. The second check should name the app container, require a read-only root filesystem and return 1. Look in `deploy/helm/platform-service/templates/deployment.yaml` for the writable `/tmp` volume. Explain why the JVM can still use temporary files. Rerun the clean check and confirm it passes without changing the cluster.

## Drill 5: NetworkPolicy blocks a call

```bash
kubectl -n default run curl --rm -it --image=curlimages/curl -- \
  curl -m 5 orchestrator-service.dev.svc/api/needs
```
It times out (NetworkPolicy only allows the same namespace). Run the same pod with `-n dev` and it works.
**Say it:** "Default-deny with explicit allows. When a new service can't reach another, NetworkPolicy is one of the first things I check."
(kind's default CNI doesn't enforce NetworkPolicy; install Calico to see the block.)

## Python drill. Running but unready

No cluster required. From the repository root with Python and PyYAML, feed this deliberately simplified example into the [health CLI](learn/07-python.md). The Deployment reports one ready replica, but the pod has just lost readiness.

```bash
python -m platform_lab health -n dev --service catalog-service --stdin <<'JSON'
{"kind":"List","items":[
  {"kind":"Deployment","metadata":{"name":"catalog-service","namespace":"dev","generation":2,
   "labels":{"app.kubernetes.io/name":"catalog-service"}},"spec":{"replicas":1},
   "status":{"observedGeneration":2,"replicas":1,"updatedReplicas":1,"readyReplicas":1,"availableReplicas":1}},
  {"kind":"Pod","metadata":{"name":"catalog-abc","namespace":"dev","labels":{"app.kubernetes.io/name":"catalog-service"}},
   "status":{"phase":"Running","conditions":[{"type":"Ready","status":"False"}]}}
]}
JSON
echo "$?"
```

1. Expect `NotReady Running` and exit 1. In a cluster, inspect the readiness probe and pod events.
2. Repeat with the pod condition changed to `"True"`. Expect exit 0.
3. Keep the pod ready and change `observedGeneration` to 1. The controller has yet to observe generation 2, so expect exit 1 again.
4. Run `python -m platform_lab values --service catalog-service --env prod --tag 12345678 --replicas 2`. Expect exit 2 because production uses an HPA. Replace `--replicas 2` with `--min-replicas 2 --max-replicas 6` and inspect the YAML.

**Say it aloud.** “I tested the health decision with a reproducible input, then checked the live command separately. A green pod count alone can hide an incomplete rollout.”

## Drill 6: Incremental build

```bash
git checkout -b drill && echo "// x" >> catalog-service/src/main/java/com/platformlab/catalog/CatalogApplication.java
git commit -am drill && scripts/changed-modules.sh main      # -> catalog-service
mvn -pl catalog-service -am verify                            # builds only what's needed
```
Now touch `common/` and run the script again → `ALL`.
**Say it:** "With hundreds of modules, building only what changed plus what depends on it keeps feedback fast, and any change to shared code still triggers the full build."

## Drill 7: Air-gap transfer

```bash
rm -rf airgap/out && mvn -q -Dmaven.repo.local=airgap/out/m2 dependency:go-offline verify
python3 airgap/airgap_bundle.py manifest --repo airgap/out/m2 --images airgap/images.txt --out airgap/out/manifest.json
echo '[]' > airgap/out/have.json
python3 airgap/airgap_bundle.py diff --manifest airgap/out/manifest.json --have airgap/out/have.json --out airgap/out/missing.json
python3 airgap/airgap_bundle.py bundle --manifest airgap/out/missing.json --repo airgap/out/m2 --out airgap/out/bundle.tar.gz
python3 airgap/airgap_bundle.py verify --bundle airgap/out/bundle.tar.gz
```
Then prove the offline build works: `mvn -o -Dmaven.repo.local=airgap/out/m2 verify` (`-o` = offline).
**Say it:** "Generate the exact dependency list from the build itself, diff it against what the high side already has, move only the gap, and verify every hash before importing."

## Search drill. Keep reading during a catalog outage

No cluster needed. Follow the [search guide](learn/05-elasticsearch.md#try-it) through the first successful query. In the repo root, run these commands in one shell.

```bash
export COMPOSE_FILE=compose.search.yaml
curl -fsS localhost:9200/_cat/aliases/lab-products
docker compose stop catalog
curl -i -X POST localhost:18082/api/search/reindex
curl -fsS 'localhost:18082/api/search?q=analytic'
curl -fsS localhost:9200/_cat/aliases/lab-products
```

The rebuild should return 503. Search should still find `report`. Check that the alias points to the same index. Use `docker compose logs --tail=80 search` to find the failed catalog request.

```bash
docker compose start catalog
scripts/check-search.sh
curl -fsS localhost:9200/_cat/aliases/lab-products
docker compose down -v
unset COMPOSE_FILE
```

The smoke test waits for recovery and rebuilds twice. The alias should now point to a new index and each product should appear once. Cleanup removes the disposable stack and its data.

**Say it aloud.** “I checked freshness separately from availability. Search could still answer requests even though the source was offline and the refresh failed.”

## Angular drill. Search goes offline

Start the [Atlas portal](learn/06-angular.md#run-the-local-exercise) and keep the same shell with both Compose files selected. Confirm that searching for `overhead` returns Imagery.

1. Run `docker compose stop search`. Clear the search box and type `overhead` again.
2. Look for the search error. Choose **Show catalog** and confirm the three cards still load. Open **Service status**. Search should be unavailable while catalog and orchestrator are ready.
3. Open the browser’s Network panel. Compare the failed `/api/search` request with the working `/api/products` call. Inspect `docker compose logs --tail=30 portal`.
4. Run `docker compose start search`. Use **Check again** until search is ready, then repeat the query. Elasticsearch stayed up, so the existing index should still work.

**Say it aloud.** “I checked each API separately. The catalog still worked, so I could keep browsing while I diagnosed search.”

## Drill 8: Terraform tag change

Add `CostCenter = "lab"` to `default_tags` in `infra/terraform/envs/dev/versions.tf` and run `terraform plan`. Every resource shows a tag update, and no resource code changed.
**Say it:** "A tagging standard is one config line in Terraform, not a code change in a custom provisioning tool."

## Drill 9: EKS upgrade plan

Bump `kubernetes_version` from `1.31` to `1.32` and run `terraform plan`. Read the order: control plane first, then node group, then add-ons.
**Say it:** "One minor version at a time: check deprecated APIs first, upgrade the control plane, then roll nodes behind PodDisruptionBudgets so services stay up, then the add-ons."

## Resilience drill. Prove the circuit opened and closed

Use a disposable local search stack with no other writers. Follow the [resilience guide](learn/09-resilience.md#run-the-drill) to start it. Predict which operation should still work after the catalog stops.

```bash
scripts/check-resilience.sh
docker compose -f compose.search.yaml logs search | grep 'Catalog circuit'
```

1. Compare the three k6 summaries. Find the request count, failed checks and p95 duration for each phase.
2. Match the fourth HTTP 503 to a circuit rejection. Confirm the index behind the alias stayed fixed through the outage and changed after recovery.
3. Find the transitions from closed to open, open to half-open and half-open to closed. Explain why waiting ten seconds alone cannot refresh the index.
4. Run the failed-probe test in the guide. Explain why a failed probe starts another cooldown. Clean up the stack using the guide.

## Drill 10: Schema migration with Flyway (and what happens when you skip it)

Run Postgres and the orchestrator against it (commands in the README, "Run it"). Submit a need. Then:

1. Add a field without a migration. Add `private String notes;` to `NeedEntity` and rebuild. Run `mvn -pl orchestrator-service -am verify`: the context fails to start with `Schema-validation: missing column [notes] in table [needs]`. That is `ddl-auto: validate` catching the drift before it ships.
2. Add the migration. Create `orchestrator-service/src/main/resources/db/migration/V3__add_notes.sql` containing `ALTER TABLE needs ADD COLUMN notes VARCHAR(500);`. Rebuild and restart against the same database. The log shows `Migrating schema "public" to version "3 - add notes"`, and the need you submitted earlier is still there.
3. Look at the history: `docker exec pg psql -U platformlab -d platformlab -c "select version, description, success from flyway_schema_history"`.
4. Break the rule. Edit `V1__create_needs.sql` (add a comment line) and restart. Flyway refuses with a checksum mismatch: applied migrations are immutable. Revert the edit.
5. Bypass the API: `docker exec pg psql -U platformlab -d platformlab -c "insert into needs values (gen_random_uuid(),'x','imagery','east',9,'TASKED',null,now())"`. The `CHECK` constraint rejects priority 9, so the database protects itself even from callers that skip validation.

Revert your changes with `git checkout -- . && git clean -fd orchestrator-service`.
**Say it:** "The schema lives in versioned migrations that run the same way on every environment, Hibernate only validates against them, and applied migrations are never edited, so dev, CI and prod can't drift apart."

## Drill 11: Metrics, trace IDs and alerts you can test

No cluster needed. Build once with `mvn -B -ntp verify`, then:

1. **Read the metrics.** `java -jar orchestrator-service/target/orchestrator-service.jar`, submit one fillable and one unfillable need (README, "Run it"; use region `north` for the second), then `curl -s localhost:8080/actuator/prometheus | grep -E '^needs_submitted|seconds_count.*api/needs'`. Find the 201 and the 422 lines, and the two `needs_submitted_total` series.
2. **Follow a trace ID.** In the app's console output, find the `NeedController` line. The `[32 hex chars-16 hex chars]` part is the trace and span ID. Restart with `TRACING_SAMPLING_PROBABILITY=0.0` and submit again: the ID is still there. Sampling decides what is *exported*, not whether a request is correlated.
3. **Collector down.** Restart with `MANAGEMENT_OTLP_TRACING_ENDPOINT=http://localhost:4318/v1/traces TRACING_SAMPLING_PROBABILITY=1.0` (nothing listens on 4318). Submit a need: you still get a 201, and a few seconds later the log says `Failed to export spans`. Tracing problems never take the service down.
4. **Test the alerts.** Get `helm` and `promtool` (the CI job shows the download), then run `scripts/check-alert-rules.sh`: `SUCCESS`. Now edit `metrics.prometheusRule.errorRateThreshold` in `deploy/helm/platform-service/values.yaml` from `0.05` to `0.2` and run it again: test 2 fails, because 10% errors no longer trip the alert. Revert.
5. **Feel the cardinality problem.** In `NeedController.countSubmission`, add `.tag("productType", ...)` using the request's product type (pass it in), rebuild, and submit 30 needs with product types `x1`…`x30` in a loop. Count the series: `curl -s localhost:8080/actuator/prometheus | grep -c '^needs_submitted_total'`. Every distinct value is a new time series held in Prometheus memory forever. Revert with `git checkout -- .`.
6. **(With a cluster running kube-prometheus-stack)** Install with the dev values file, open Prometheus → Status → Targets and see the pods. Then set `--set metrics.prometheusNamespace=nowhere` and upgrade: the targets go down while the pods stay healthy, and `PlatformServiceDown` goes pending, then firing after 5 minutes.

**Say it:** "Metrics tell me something's wrong, traces tell me where, logs tell me why, and the trace ID ties the three together. I alert on what users feel, error rate and latency, plus a dead-man's check with `absent()`, and I unit-test the alert rules so they can't silently rot."

## Drill 12. Catch up after a consumer outage

Skip the cluster setup. Follow the [Kafka walkthrough](learn/03-kafka.md) through the first successful notification. Wait for the group to commit its offset, then run this command in terminal C.

```bash
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server localhost:9092 --describe --group notifications
```

1. Check that `LAG` is zero. Stop only the notification worker with Ctrl+C in terminal A.
2. Submit one more east imagery request in terminal C. Save the returned ID. Repeat the group command after the producer sends the record.
3. Look for no active members and lag of one. The end offset advanced while the group’s committed offset stayed put.
4. Restart `java -jar notification-service/target/notification-service.jar`. Match the saved ID to the log. Repeat the command until lag reaches zero.
5. Stop both Java processes and run `docker compose down`.

**Say it aloud.** “I checked the gap between the group’s bookmark and the end of the log. The worker caught up after restart without anyone resubmitting the request.”

## Disaster recovery drill. Restore an authoritative record and rebuild search

Use sample data only, with Docker Compose v2 and Python 3.12. Build the jars
before the drill; it creates and cleans up a uniquely named project.

```bash
mvn -B -ntp verify
python -m unittest discover -s recovery_lab/tests -v
python -m recovery_lab drill --output recovery-evidence/practice-01
cat recovery-evidence/practice-01/report.json
python -m recovery_lab verify recovery-evidence/practice-01/backup
```

**Break it:** the drill stops the source API and database, restores to a
separate empty database, then destroys only its own Elasticsearch anonymous
volume. It leaves the source intact until cleanup.

**Find it:** compare the source record from before the dump with the restored
record. The intentionally submitted post-backup record should return 404.
Before search is reconstructed, the replacement Elasticsearch must have no
`lab-products` alias. Review the measured times in the report.

**Fix it:** the drill starts the restored API, checks an exact record and a new
write, rebuilds the search snapshot, and checks counts and queries. Try
`--max-rpo 0.001` with a new output directory to see the objective fail even
when restoration succeeds. Never corrupt the only copy of a backup. The
offline tests demonstrate tampering on disposable fixtures.

**Separate Kubernetes exercise:** after building the catalog, run
`scripts/test-gitops.sh` in an environment with kind and kubectl. The disposable
cluster test deletes the catalog Deployment after checking scale drift,
requires a new Deployment UID and verifies healthy pods and GitOps status.
This is stateless workload recovery, not a cluster or persistent-volume backup.

Details and limits: [Milestone 10](learn/10-disaster-recovery.md).

## SRE drill. Decide what the error budget is telling you

Use Helm, yq, promtool and Python 3.12 from the repo root.

```bash
scripts/check-alert-rules.sh
python -m unittest discover -s sre_lab/tests -v
```

**Break it:** inspect the scenarios in
`deploy/observability/slo-rules.test.yaml`. They simulate error ratios of
2% (fast burn) and 0.8% (slow burn), a recovered short window, counter resets
and missing traffic. The tests render the actual Helm rules; they do not
send real failing requests to production.

**Find it:** with 99.9% request availability the 0.1% budget makes a 2% error
ratio about 20x burn. Use the budget panel to decide whether an incident left
budget debt, even if both short burn windows have returned to zero.
Probe traffic and another namespace do not count.

**Fix it:** follow the [incident runbook](SRE-INCIDENT-RUNBOOK.md). In a
monitoring-enabled disposable lab, port-forward the reviewed Prometheus
service; read the signal for the actual service and namespace:

```bash
python -m sre_lab --service catalog-service --namespace lab
echo $?
```

Exit 0 means SLO inputs support review, 1 means hold, 2 means unknown.
Stopping the port-forward should return 2, rather than approve a release.
Do not stop or mutate a shared monitoring stack. The [SRE walkthrough](learn/11-site-reliability.md)
explains what the numbers prove and what they cannot prove.


## Platform engineering drill. Onboard a service without copying a repository manually

Use Python 3.12 from the repo root. Create a fresh output directory, not an
existing service checkout.

```bash
python -m unittest discover -s developer_platform/tests -v
mkdir -p developer-out
python -m developer_platform scaffold --service inquiry-service \
  --owner platform-team --tag 0123456789ab --output developer-out/inquiry
python -m developer_platform score developer-out/inquiry
```

**Break it:** in the generated practice copy only, set
`networkPolicy.enabled` to false in `profiles/prod.json`. Rerun the score.

**Find it:** identify the environment-profile failure, the owner in
`service.json`, and the exact source of the inherited chart defaults.
Review why a static nine-category score cannot prove running behavior.

**Fix it:** restore the network policy and confirm that the score is 9/9.
With JDK 21, Maven 3.9+, Helm, OPA, Docker and curl available, run:

```bash
(cd developer-out/inquiry && bash scripts/verify-service.sh)
```

The script builds the service, tests the API/probes/metrics, renders both
profiles, runs OPA and removes its own loopback-only test container.
No deployment is authorized. [Milestone 12](learn/12-platform-engineering.md)
explains the golden path and remaining production controls.


## Progressive delivery drill. Promote and roll back a candidate

With JDK 21, Maven, Docker, kind, kubectl, Helm and Python 3.12:

```bash
python -m unittest discover -s progressive_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p progressive-evidence
python -m progressive_lab --output progressive-evidence/rehearsal-01
cat progressive-evidence/rehearsal-01/report.json
```

**Break it:** the exercise scales only the disposable green release to zero
and closes its local port forward after selecting the first canary weight
or blue-green cutover. It also supplies a synthetic SRE hold and missing
gate. Do not stop a shared cluster or edit real routing.

**Find it:** examine the traffic window request totals, per-slot errors, p95
latency and SRE evaluation. A 10% failed canary sends 10 of 100 requests to
green; a failed full cutover sends all 100. A hold or unknown blocks exposure.

**Fix it:** the exercise routes all new requests to blue and verifies 100
successful blue requests, then restores the disposable candidate before the
next test. The cluster and forwards are removed on exit. Inspect the JSON
report for six expected outcomes and any cleanup errors. These are synthetic
traffic and mocked Prometheus inputs, not a production release. See
[Milestone 13](learn/13-progressive-delivery.md).


## Autoscaling drill. Grow under load, recover when idle

Requires Python 3.12, JDK 21, Maven, Docker, kind, kubectl, Helm and curl.
Use a fresh output path and enough resources for four Java pods.

```bash
python -m unittest discover -s capacity_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p capacity-evidence
python -m capacity_lab --output capacity-evidence/rehearsal-01
cat capacity-evidence/rehearsal-01/report.json
```

**Break it:** the local tests prove unavailable CPU metrics and a stale PDB
cannot satisfy a scale or recovery gate. The live drill attempts a real
voluntary eviction at the two-pod minimum; it must be refused by the
disruption budget. Do not change a real HPA or disable Metrics Server
on a shared cluster.

**Find it:** inspect the observation series, the HPA current/desired/ready
replicas, CPU percentage, PDB status and the load Job counts. The request
plan grows from 200m CPU and 512Mi memory at two pods to 400m and 1024Mi at four.

**Fix it:** let the bounded load stop and the HPA settle back down at two
ready replicas. Inspect the second short HTTP probe and cleanup results.
The lab-specific metrics-server TLS setting is not suitable for production.
See [Milestone 14](learn/14-autoscaling-capacity.md).


## Tenant isolation drill. Verify allowed and denied paths

```bash
python -m unittest discover -s tenant_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p tenant-evidence
python -m tenant_lab --output tenant-evidence/rehearsal-01
cat tenant-evidence/rehearsal-01/report.json
```

**Break it:** before NetworkPolicy is installed, the disposable catalogs
are reachable from either tenant. Try privilege, quota and per-container
limit violations with server-side dry-run only.

**Find it:** inspect the baseline and isolated network matrices, actual
RBAC responses, quota/LimitRange defaults and security admission reasons.

**Fix it:** namespace-local label selectors and default-deny policies
must allow only the intended local path. The lab requires three stable
matrices with two successes and two timeouts and verifies tokenless pods.
Never weaken policy on a shared cluster. See [Milestone 15](learn/15-kubernetes-tenancy-security.md).


## Supply-chain drill. Trace the signed artifact, not a mutable tag

```bash
python -m unittest discover -s supply_chain_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
cat supply-evidence/rehearsal-01/report.json
```

**Break it:** the rehearsal changes the sandbox candidate tag to an
unsigned base image, compares an incorrect source revision, and changes
the SBOM bytes. The live verifier must reject each case; never do this to
a real release tag.

**Find it:** read the signed subject digest, provenance and package
inventory, and compare the negative checks.

**Fix it:** verify the original independently expected digest and signer;
render the same digest in Helm and require real HTTP readiness. See
[Milestone 16](learn/16-software-supply-chain-security.md).

## Admission governance drill. Warn, enforce, and keep policy administration separate

Run the [Milestone 17 guide](learn/17-admission-policy-governance.md) against
the same checkout's successful supply-chain report.

**Break it:** supply the wrong immutable image, a mutable candidate tag,
an unapproved registry, init/ephemeral container, or missing owner to the
disposable policy namespaces. Try to remove the enforcement label as the
developer identity.

**Find it:** distinguish an expected named CEL policy denial from a
transport failure, ordinary Kubernetes schema error, or RBAC rejection.
The unselected control namespace and approved image should still pass.

**Fix it:** use independent approved release evidence and the exact
image reference. Review warnings before applying Deny+Audit. Never
disable a production policy as a substitute for release approval.

## Workload identity drill. Separate authentication, authorization and rotation

Run the [Milestone 18 guide](learn/18-workload-identity-secrets-rotation.md).

**Break it:** present the application-audience token to the Kubernetes API;
try reading a Secret or a ConfigMap outside the granted scope. Replace the
synthetic Secret and delete the workload.

**Find it:** distinguish a real 401 from a real 403, then compare the
mounted file and environment *without printing their contents*. Old
Pod-bound credentials must fail TokenReview even after same-name recreation.

**Fix it:** grant only the required object permission, request the intended
audience, and design reload or replacement for rotated credentials.
Do not change production permissions or copy tokens into logs.

## Service mesh drill. Distinguish mTLS from authorization

Run the [Milestone 19 guide](learn/19-service-mesh-zero-trust-networking.md).

**Break it:** compare the working plaintext baseline with strict mTLS.
Call the selected workload using an unauthorized mesh principal, a
spoofed forwarded certificate header, an unapproved HTTP path or method.

**Find it:** require exact positive bodies and HTTP 200, a concrete
plaintext transport refusal, and proxy RBAC 403 for unauthorized calls.
Inspect destination metrics for the approved principal and mutual_tls.

**Fix it:** grant narrowly scoped identity and operation permission only
after review. Never weaken production mesh policy to clear a lab test.
