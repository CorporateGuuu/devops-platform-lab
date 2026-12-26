# Progressive delivery: test a small change before switching everyone

Imagine a repair shop with a proven repair bench (blue) and a new bench
(green). Rather than send every job to the new bench on day one, the manager
sends a small sample, checks the work, and increases the share. A second
approach prepares the entire new bench in parallel, verifies it privately,
then switches everyone. Keeping the first bench available makes rollback
much faster than reconstructing it after a failure.

Large programs use canary and blue-green strategies to reduce change risk.
A canary limits exposure while collecting evidence; blue-green allows a
fast traffic switch but needs capacity for two environments. Both require
observable service behavior, backward-compatible data changes, a reviewed
release policy, and a tested rollback. A deployment becoming ready is not
proof that its API or user experience is correct.

## Follow the drill

1. `progressive_lab/__main__.py` builds the existing catalog-service
   image from the Maven artifact using the shared Dockerfile. It generates
   a random kind cluster name and private kubeconfig, loads the local image,
   and installs two independently named releases (blue and green) of
   `deploy/helm/platform-service/`, with one replica each and the existing
   hardening, health probes and NetworkPolicy. Neither release is production.
2. The CLI forwards each actual Kubernetes Service to a distinct loopback
   port. `progressive_lab/rollout.py` runs a third loopback HTTP listener
   as a **lab gateway**. It accepts only GET /api/products, never follows
   redirects, and sends requests to blue or green. An explicit routing
   weight deterministically interleaves traffic over 100 requests, and
   the gateway returns the selected slot in X-Lab-Slot.
3. Start at 100% blue and establish a stable baseline. For canary, try
   10%, 25% and 100% green. For blue-green, preview 10 direct green
   requests before switching to 100% green. Every traffic window sends
   100 live GET requests. Verify the expected exact split, valid catalog
   body, zero errors, and p95 response latency at most 500ms per active
   slot. Require at least 10 observations for each active slot.
4. Before shifting and after each window, call the existing read-only SRE
   reader `sre_lab/__main__.py`. The `progressive_lab/fixture.py` serves
   scoped synthetic Prometheus instant-vector responses: favorable, hold
   or absent. Wrong or missing telemetry holds the rollout. The fixture
   is deliberately labeled synthetic; there is no monitoring installation
   or real 30-day SLO in this exercise.
5. A failed window or SRE hold/unknown switches new traffic back to blue,
   then sends another 100 requests to prove stable recovery. If blue fails,
   the controller reports rollback-unverified, not success. To rehearse
   an outage, the CLI scales only green down to zero and stops its port
   forward during the first traffic step. After rollback, it restores green
   for the next scenario.
6. The drill writes measured JSON evidence and cleans up the private kind
   cluster, loopback forwards and uniquely tagged image. CI uploads the
   report; it does not publish an image, mutate a shared cluster or change
   Argo CD applications.

```text
Maven jar -> non-root image -> disposable kind
                              |              |
                           blue Helm      green Helm
                              |              |
                         loopback lab gateway: 0 / 10 / 25 / 100% green
                                      |
                           sample API + synthetic SRE input
                                      |
                         promote in lab OR route back to blue
```

## Run from the repository root

Requires Python 3.12, JDK 21, Maven 3.9+, Docker, kind, kubectl and Helm.
Use a machine with enough capacity for two Java pods and a kind node.
Build dependencies and container images must already be available or
downloadable. The script creates a separate cluster and kubeconfig and
does not use your current context.

```bash
python -m unittest discover -s progressive_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p progressive-evidence
python -m progressive_lab --output progressive-evidence/rehearsal-01
cat progressive-evidence/rehearsal-01/report.json
```

Choose a new output directory per run. Inspect the healthy canary and
blue-green results, hold, absent telemetry and both failure rehearsals.
For the failed canary, green should have 10 failed requests out of 100;
for a failed cutover, green should have 100. The final verified rollback
window should have 100 blue requests and zero green. No data migrations
or stateful write traffic are performed. Both slots run the same application
artifact deliberately: the exercise tests routing and failure behavior,
not the compatibility of two genuinely different application versions.

## What breaks and how to notice

| Signal | Response |
|---|---|
| Green is unready | Stop; inspect probes, pods and release configuration. |
| Wrong traffic share or missing slot label | Hold; verify routing and attribution. |
| Candidate rejects requests or latency exceeds threshold | Switch new requests back to blue; verify stable window. |
| SRE budget hold, invalid or absent measurement | Do not expand the candidate exposure. |
| Stable verification fails after rollback | Escalate as an incident; a route switch is not recovery proof. |
| GitOps reverts a live patch | In a real system change the reviewed desired state or use a controller-owned routing field. |

The deterministic gateway is intentionally **not** a Kubernetes ingress,
service mesh, Argo Rollouts controller, or production load balancer.
The traffic window is short, sequential and synthetic (no real user
traffic, concurrent sessions, connection draining or statistically
meaningful availability proof). A real rollout needs an authorized
controller, genuine separate image revisions, independent candidate metrics,
live SRE evidence, capacity and compatibility testing, and durable promotion
and rollback state in Git. This exercise never grants production deployment
authorization. The SLO rules in milestone 11 remain unchanged.

## Interview answer

> I built a lab showing how to keep the stable and candidate instances
> independent. I deployed two Helm releases in a fresh kind cluster and
> used a loopback weighted gateway to test a staged canary and blue-green
> cutover. Each step checked observed request distribution, actual catalog
> responses and p95 latency; the existing SRE reader rejected hold or
> missing gate evidence. I simulated candidate loss and rerouted all new
> requests to stable, validating that stable still worked. In a real
> platform I'd use a reviewed rollout controller and genuine per-version
> metrics and reconcile rollback in Git; a short lab sample isn't a
> production SLA or proof of safe database migration.
