# Kubernetes autoscaling and capacity management

Think of a repair shop with two staffed benches. During a rush, a manager
adds benches temporarily rather than paying for the peak setup all day.
The manager needs a measurement of work, a minimum safe staffing level,
an upper bound and a reliable way to know the rush is over.

Large platforms do the same with workloads. The Horizontal Pod Autoscaler
(HPA) periodically compares resource metrics against a target and changes
the Deployment's desired replica count. Requests guide scheduling and
provide the denominator for CPU utilization; limits cap CPU or memory.
A PodDisruptionBudget (PDB) controls voluntary eviction, not every outage
or a Deployment controller's ordinary scale-in.

## Follow the exercise

1. `capacity_lab/__main__.py` creates a randomly named kind cluster with
   its own kubeconfig, builds the existing catalog image and loads it
   locally. The exercise never uses the current kubeconfig or applies
   resources to a shared cluster.
2. Install the pinned upstream Metrics Server v0.8.0 manifest
   ([release](https://github.com/kubernetes-sigs/metrics-server/releases/tag/v0.8.0))
   and wait for the real `v1beta1.metrics.k8s.io` API to become available.
   The insecure-kubelet-TLS exception is specific to this disposable kind
   environment; never use it to bypass certificate validation in production.
3. Install the shared `deploy/helm/platform-service/` Helm chart with
   two to four replicas, 40% average CPU utilization target, a 30-second
   scale-down stabilization window, 100m CPU and 256Mi memory requests,
   500m CPU and 512Mi memory limits, and PDB minAvailable=2. The optional
   `autoscaling.behavior` values field leaves existing profiles unchanged.
4. Poll actual HPA, Deployment and PDB status. Require measured CPU,
   active scaling, two ready replicas and a current disruption budget
   that allows zero evictions. Submit an actual Eviction API request
   for one baseline pod, require a PDB denial and check its UID.
5. `capacity_lab/CapacityLoad.java` runs inside a bounded Kubernetes Job.
   Sixteen workers send synthetic GET /api/products requests via the real
   ClusterIP service, with HTTP timeouts, a 150-second deadline and
   response checks. Observe more than two ready replicas within the
   configured maximum and a PDB that permits at least one disruption.
   Record request successes and errors; the lab fails above its short
   sample error threshold, not a production SLA.
6. After the load finishes, wait for actual metrics to drop and the HPA
   to settle at two ready replicas again. Check the PDB and run a short
   second HTTP Job to verify recovery. The report includes observed replica
   counts, CPU percentages, timings, request counts and cleanup results.
7. `capacity_lab/model.py` validates gate inputs and calculates reserved
   capacity at the minimum and maximum. Missing/malformed telemetry or a
   stale PDB cannot prove a successful gate. Remove the isolated cluster,
   temporary kubeconfig and uniquely tagged image on exit. CI uploads
   only the JSON report.

```text
bounded in-cluster HTTP workload -> ClusterIP -> catalog replicas
                                                   |
                                       metrics-server -> HPA
                                                   |
                                     desired (2 to 4 replicas)
                                                   |
                                   PDB guards voluntary eviction
                                                   |
                             load ends -> scale in -> recovery probe
```

## Capacity planning

| App replicas | CPU requested | Memory requested | CPU limit total | Memory limit total |
|---|---:|---:|---:|---:|
| 2 (minimum) | 200m | 512Mi | 1000m | 1024Mi |
| 4 (maximum) | 400m | 1024Mi | 2000m | 2048Mi |

The 40% CPU target is about 40m per pod because each pod requests 100m.
At four replicas the reservation is 200m CPU and 512Mi higher than at
two. These numbers are application-container requests and limits, not
the actual CPU/memory usage, free node capacity, cloud invoice, or
guaranteed achievable peak. The JSON includes the node's allocatable
resources for context, but the control plane, Metrics Server, load Job
and other system containers also consume capacity. HPA scales pods,
not nodes or cloud infrastructure; in a real EKS program pair appropriately
sized requests with cluster/node autoscaling and a reviewed capacity
and pricing model. Measure workload latency, throttling, memory and
cost over a longer period before tuning production resources.

## Run from the repository root

Requires JDK 21, Maven, Python 3.12, Docker, kind, kubectl, Helm, curl and
network access for Maven/image/Metrics Server dependencies. Use a
disposable machine with enough capacity for the kind node and four Java pods.

```bash
python -m unittest discover -s capacity_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p capacity-evidence
python -m capacity_lab --output capacity-evidence/rehearsal-01
cat capacity-evidence/rehearsal-01/report.json
```

Choose a new output directory per run. The job commands reference only
the lab's hard-coded namespace, Service, and private context. This is
synthetic load, not a capacity benchmark, chaos test of production,
or a test of cluster/node autoscaling.

## What breaks and how to notice

| Signal | Response |
|---|---|
| CPU utilization unknown | Inspect Metrics API, Metrics Server, kubelet TLS and pod CPU requests. Do not interpret missing metrics as idle. |
| HPA requests replicas but pods stay pending | Check CPU/memory scheduling and node allocatable resources. |
| CPU high and at maximum | Check latency, throttling, capacity limits and real demand before changing the replica ceiling. |
| Eviction returns disruption-budget refusal | Check desired vs healthy pods; do not bypass the PDB during maintenance. |
| Scale-in delayed | Inspect stabilization window, remaining load, readiness and actual metrics. |
| Memory limit exceeded | Inspect OOMKilled and rightsize the application; CPU HPA does not resolve memory pressure by itself. |

## Interview answer

> I created an isolated Kubernetes lab using the real Metrics Server and CPU
> HPA. I configured requests and limits, minimum/maximum replicas, and a
> scale-down stabilization window. I drove bounded real HTTP traffic from an
> in-cluster Job, verified scale-out and scale-in from controller state, and
> checked that the actual Eviction API refused a voluntary disruption below
> our safe minimum. I separated requested capacity from actual consumption
> and cloud costs. In production I'd tune against live SLOs, test realistic
> load, review node autoscaling and memory limits, and keep change control
> and rollback in Git.
