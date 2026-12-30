# Milestone 19 — Kubernetes service mesh and zero trust networking

## Why it matters

Think of a secured building: a network address tells you where a person
stands, not whether their badge permits a particular room. A mesh issues
and checks workload certificates, encrypts service-to-service traffic,
and evaluates authorization at the receiving workload. TCP access,
authentication and permission to perform an HTTP operation are separate
checks. NetworkPolicy remains important for broader network boundaries.

## Trace the real request

1. `mesh_lab/__main__.py` makes a private, randomly named kind cluster
   with its own kubeconfig. It installs the pinned Istio 1.32.2 base and
   istiod charts from the official Helm chart repository. The node
   platform is used for preloading the public Istio and probe images.
2. `mesh_lab/model.py` creates a mesh namespace with injection enabled,
   a deliberately unmeshed namespace, two distinct mesh ServiceAccounts
   and one plaintext client. Two tiny, synthetic HTTP services return
   known public and private bodies. Assert the actual injected sidecars
   and the non-mesh controls before testing traffic.
3. Begin with a workload-scoped PERMISSIVE PeerAuthentication. Confirm
   both mesh clients and a plaintext client can reach the target; prove
   the private route exists, direct Pod-IP plaintext works, and the
   unmeshed control service is alive.
4. Change only the selected server to STRICT mTLS. Both mesh identities
   can still call it; the plaintext client must get a specific connection
   reset/empty reply through service DNS and direct Pod IP, while the
   unrelated unmeshed control still works. A timeout or other arbitrary
   failure does not count as a valid mTLS refusal.
5. Apply an ALLOW AuthorizationPolicy selecting the same receiving
   workload, requiring the certificate-derived approved ServiceAccount
   principal and exactly GET /public. The untrusted mesh principal, its
   spoofed forwarded-client-certificate header, approved /private and
   approved POST must receive the proxy's RBAC 403; permitted requests
   remain healthy. Require two consecutive complete matrices to account
   for asynchronous policy convergence.
6. Read destination-side Envoy Prometheus telemetry via pilot-agent.
   Require three new HTTP 200s bearing the exact approved source
   principal, destination service/namespace and mutual_tls policy label.
   Merely seeing HTTP 200 or an injected sidecar is not proof of mTLS.

The CI uploads a JSON report with check labels, matrices, HTTP codes
and counter delta, then removes only its own disposable cluster.

## Run it

Use Python, Docker (single-platform export support), kind, kubectl and
Helm. No existing cluster is required or used.

```bash
python -m unittest discover -s mesh_lab/tests -v
mkdir -p mesh-evidence
python -m mesh_lab --output mesh-evidence/rehearsal-01
cat mesh-evidence/rehearsal-01/report.json
```

Use a fresh output directory. The charts and images are public pinned
versions/tags, not independently signed release artifacts. This exercise
does not run the production catalog, change a shared cluster, or expose
an ingress.

## Failure symptoms and limits

- Plaintext fails in STRICT mode: expected only after a working plaintext
  baseline, positive mesh clients and a working unmeshed control.
- HTTP 403 with proxy RBAC body: peer authentication succeeded but
  authorization did not allow the identity or method/path. A timeout,
  unrelated 403, ordinary 404 or proxy outage is not an authorization
  result.
- A missing sidecar or counter never growing: inspect injection labels,
  control-plane/proxy state, policy selector and telemetry labels. Do
  not weaken verification just to make a CI check green.
- Istio sidecar mTLS encrypts proxy-to-proxy, not every in-Pod hop.
  This is not a production zero-trust architecture or a substitute for
  network policies, admission, independent identity trust, JWT user
  authentication, ingress/egress control, certificate rotation tests,
  operational monitoring or a multi-cluster threat model. No claim is
  made about ambient mode, latency at scale or attack-proof networking.

References: [Istio supported releases](https://istio.io/latest/docs/releases/supported-releases/),
[Helm install](https://istio.io/latest/docs/setup/install/helm/),
[Peer authentication](https://istio.io/latest/docs/tasks/security/authentication/authn-policy/),
[AuthorizationPolicy](https://istio.io/latest/docs/reference/config/security/authorization-policy/),
[standard metrics](https://istio.io/latest/docs/reference/config/metrics/).

## Interview answer

> I use mutual TLS to authenticate peers and encrypt in-mesh traffic,
> then enforce least privilege at the receiving sidecar using the
> certificate-derived workload principal and HTTP operation. My isolated
> Istio rehearsal proves a working plaintext baseline, strict mTLS
> rejection, an authenticated-but-unauthorized identity, method and path
> denials, and continued approved traffic. I correlate the actual response
> with destination telemetry showing the expected principal and mutual TLS.
> I would still enforce network and admission boundaries and protect
> independent identity, egress, ingress and operational trust in production.
