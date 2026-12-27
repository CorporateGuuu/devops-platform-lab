# Milestone 15 — Kubernetes multi-tenancy and runtime security

## Why this matters

Think of a shared Kubernetes cluster as an office building. Namespaces are
rooms, RBAC governs who can request access to objects, NetworkPolicies
govern traffic between workloads, quotas cap shared resources, and Pod
Security Admission inspects a workload before admitting it. A namespace
alone is not an isolation boundary.

Large programs use these controls together to reduce accidental cross-team
access and resource contention. These are application-team boundaries in a
shared lab, not protection from a hostile cluster administrator or node.

## Flow in this repository

1. `tenant_lab/model.py` builds two disposable namespaces with Restricted Pod
   Security labels (pinned to v1.37), a CPU/memory/pod quota and LimitRange,
   a tokenless service account, and a Role/RoleBinding granting only get on
   `tenant-info` in the local namespace.
2. `tenant_lab/__main__.py` creates a random kind cluster with a private
   kubeconfig and a digest-pinned kind node image. kindnet implements
   NetworkPolicy in current kind releases. It builds the real catalog
   service and installs one restricted, tokenless Helm workload per tenant.
   The chart's ordinary network policy is disabled **only here** to allow
   the stricter namespace policy to be exercised without additive rules.
3. `tenant_lab/TenantProbe.java` uses the installed catalog pod IP and
   actual HTTP readiness endpoint. Before isolation, all four source and
   destination pairs must return HTTP 200. After applying default-deny
   ingress and egress plus local probe-to-catalog TCP/8080 rules, both
   cross-tenant paths must time out while both local paths remain healthy
   in three consecutive matrices. Arbitrary command failures are not
   counted as network denial.
4. The administrator impersonates each reader service account and makes
   actual API requests: read its own named ConfigMap, deny cross-tenant
   and other ConfigMaps, secrets listing, and pod creation. This verifies
   Kubernetes authorization policy, not token issuance.
5. Server-side dry-run creates verify resource defaulting and specific
   rejection by the quota, per-container LimitRange, and Restricted Pod
   Security Admission. Even an unexpected admission cannot launch an
   unsafe fixture. Both live workloads must remain tokenless and each
   namespace retains two live pods.
6. A JSON report records checks, failures and cleanup. CI requires success;
   missing or ambiguous evidence is failure.

## Run from the repo root

Requires Python 3.12, JDK 21, Maven, Docker, kind v0.33.0, kubectl and Helm.
The node image digest is from the upstream kind v0.33.0 release.

```bash
python -m unittest discover -s tenant_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p tenant-evidence
python -m tenant_lab --output tenant-evidence/rehearsal-01
cat tenant-evidence/rehearsal-01/report.json
```

Use a new output directory. The isolated cluster and image are removed
on exit; do not run this against a shared cluster.

## What breaks and how to notice

| Signal | Response |
|---|---|
| Cross-tenant HTTP returns 200 | Check whether the CNI enforces NetworkPolicy, selectors and additive allow rules. |
| Local traffic times out | Inspect workload readiness and both ingress and egress rules. |
| RBAC returns Forbidden | Inspect subject, namespace and resourceName; do not broaden permissions to cluster-admin. |
| Quota rejects a pod | Check actual requests, limits and aggregate quota usage. |
| Pod Security refuses a workload | Fix the security context rather than weakening the namespace policy. |
| Unexpected timeout or failed exec | Treat as unknown; repeat only after checking positive controls. |

## Boundaries

Direct pod-IP traffic intentionally does not test DNS, service routing,
ingress, external egress or a service mesh. NetworkPolicies are additive:
a broader allow rule can undermine the expected boundary. RBAC tests
impersonation, not login, token use, cloud IAM or secrets encryption.
Pod Security is admission-time policy, not an anomaly detector. Resource
quota is a reservation/admission control, not performance isolation or a
cloud cost guarantee. This is not a hardened multi-customer production
cluster or a penetration test.

References: [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/),
[RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/),
[Pod Security Admission](https://kubernetes.io/docs/concepts/security/pod-security-admission/),
[ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/),
[kind v0.33.0](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0).

## Interview answer

> I rehearse defense in depth using two namespaces, real CNI-enforced
> NetworkPolicies with a positive baseline, tightly scoped RBAC, tokenless
> workloads, quota/LimitRange admission and Restricted Pod Security. I
> require explicit local success alongside remote denial and inspect
> specific API rejection reasons rather than treating arbitrary failures
> as security evidence. A production design also needs workload identity,
> audited control-plane access, policy governance, encrypted secrets,
> supply-chain controls and a threat-model-driven decision about whether
> tenants need separate clusters.
