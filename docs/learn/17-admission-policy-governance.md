# Milestone 17 — Kubernetes admission control and policy governance

## Why this matters

Imagine a loading dock. Milestone 16 checks the shipment's signed paperwork
and approved tracking number before release. The dock guard still has to
allow only the approved box onto the truck. Kubernetes admission is that
guard: it can reject an authenticated and authorized API request before a
workload is persisted. RBAC determines who may make the request; admission
determines whether the requested object conforms to policy.

Native ValidatingAdmissionPolicy (stable since Kubernetes 1.30) runs CEL
in the API server. This lab combines a policy (logic) with bindings (scope
and action), without installing an external validating webhook.

## Follow the request

1. The existing `supply-chain-security` job generates and verifies a
   real OCI image, provenance and SBOM, and uploads its report. The new
   dependent `admission-governance` job downloads that same workflow's
   artifact. `admission_lab/policy.py` checks its success, exact checkout
   commit, matching OCI digest and repository, positive results, all six
   negative checks and clean teardown. The report is trusted as evidence
   from this CI pipeline, not as an independently signed authorization.
2. `policies()` renders two native `admissionregistration.k8s.io/v1`
   policies. They validate Pod creation/update (including the
   ephemeralcontainers subresource) and Deployment creation/update
   (the Pod template), checking exact image reference for ordinary and
   init containers, ephemeral Pod containers, and platform ownership.
   A CEL evaluation error fails closed.
3. `bindings()` maps namespace labels to Warn+Audit or Deny+Audit.
   Namespace selection avoids system namespaces. An unlabeled control
   namespace is deliberately not selected. Use the policy in warn mode
   first, then promote that namespace to enforce after remediation.
4. `admission_lab/__main__.py` makes real API calls in a randomly named kind
   cluster using a private kubeconfig, checks the named admission-policy
   messages (not generic API failures), and tests an impersonated
   developer who can create workloads but cannot change policy bindings
   or namespace scope. Update tests persist only zero-replica Deployments
   and scheduling-gated Pods, then use server-side dry-run patches.
5. The job checks the original persisted objects remain unchanged.
   It uploads generated policies, bindings and the report, then deletes
   only the disposable cluster. Read the artifact for actual outcomes.

## Run it

From a clean checkout with the tools from Milestone 16, Docker, kind,
kubectl, a Kubernetes 1.30+ kind node, and Python:

```bash
python -m unittest discover -s admission_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence admission-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
python -m admission_lab --supply-report supply-evidence/rehearsal-01/report.json --output admission-evidence/rehearsal-01
cat admission-evidence/rehearsal-01/report.json
```

Use fresh output directories. Do not point these scripts at a shared cluster.

## Troubleshooting and limitations

- No warning or denial: check policy bindings, namespace labels and CEL
  type checking. The drill waits for observable policy activation rather
  than declaring success immediately after applying YAML.
- Unapproved image: compare the full registry/repository/digest (not just
  the digest or tag) with independent release evidence. Use an authorized
  promotion to change the approved list. Do not delete a policy to ship.
- Forbidden scope change: expected for the developer identity. Policy
  definitions, bindings, namespace labels and the CI artifact chain are
  administrative trust boundaries.
- Audit action is configured; audit-log collection is not exercised.
- Only Pods and Deployments are targeted; other controller templates aren't
  checked until their Pods are admitted. Existing objects are not
  retroactively scanned or killed. The source registry is ephemeral and
  deleted; this is admission testing, not image rollout or live workload
  readiness. Milestone 16 separately proves container readiness.
- Exact-digest admission is not cryptographic verification in the API
  server. A production implementation needs protected release approval,
  durable registry and independent identity/attestation verification,
  immutable policy administration, audit ingestion, break-glass review,
  rollout and rollback procedures, and broader workload coverage.

Reference: [Kubernetes Validating Admission Policy](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/).

## Interview answer

> RBAC allows a developer to submit a Deployment; admission can still
> reject a mutable tag or unapproved OCI digest. I use native CEL rules and
> namespace-scoped bindings, start with warnings, then enable enforcement.
> My lab connects the exact verified artifact from CI to both Pod and
> Deployment APIs, checks direct and subresource updates, and confirms
> developers cannot change policy scope. I distinguish API admission
> evidence from runtime readiness and production signing trust.
