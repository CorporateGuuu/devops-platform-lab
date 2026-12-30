# Milestone 18 — Kubernetes workload identity and secrets rotation

## Why it matters

Think of a secure building: a short-lived badge is issued to a specific
employee, for a specific door. A shared master key is not a substitute for
that badge. In this lab a Kubernetes ServiceAccount identifies a workload,
a bound projected token is the badge, its audience identifies the intended
recipient, RBAC controls the allowed API actions, and deletion of the
bound Pod invalidates its credential. Secrets represent a different
problem: an application must notice changed credentials and safely reload
them rather than continue using old environment values.

Large programs combine workload identity, least privilege, short-lived
credentials and rotation to reduce exposure from long-lived static keys.

## Follow the request

1. `identity_lab/model.py` creates two isolated namespaces, a ServiceAccount
   with automatic mounting disabled, and a Role permitting only get on
   one named ConfigMap. No permission is given to read or list Secrets.
2. `pod()` explicitly projects two Pod-bound tokens: the API-server
   audience and the synthetic application audience, each requested for
   600 seconds. Decode claims only to inspect the Pod UID and audience;
   the API server, not unauthenticated decoding, determines validity.
3. `identity_lab/__main__.py` uses the actual application token with the
   TokenReview API, requiring the expected authenticated identity and
   audience, then tests a different audience and the real Kubernetes API.
   With the API token it makes real TLS-verified bearer requests to the
   disposable server. The own ConfigMap succeeds, other ConfigMap,
   cross-namespace read, Secret get and Secret list must be forbidden.
   An unrelated application audience must not authenticate to the API.
4. A random synthetic Secret is used as a mounted file and environment
   value. Replace the Secret using the current resource version, wait
   for file propagation, and verify that the existing process environment
   remains unchanged. Delete the Pod, verify the old application token
   is invalid, then recreate the same Pod name and require a different
   UID and valid new token. Both the new file and environment must hold
   the rotated value. The old token must remain invalid.
5. Only check labels and measured delay are written to the CI artifact.
   No JWT, private kubeconfig, Secret values, or raw sensitive API
   responses are retained. All synthetic data and cluster are discarded.

## Run it

Use a fresh output directory and a clean checkout with Python, Docker
(API supporting single-platform save), kind and kubectl. Keep the cluster
private; the script creates its own randomly named kind cluster and
kubeconfig, and will not target an existing cluster.

```bash
python -m unittest discover -s identity_lab/tests -v
mkdir -p identity-evidence
python -m identity_lab --output identity-evidence/rehearsal-01
cat identity-evidence/rehearsal-01/report.json
```

The probe image is the public BusyBox 1.37.0 tag, preloaded into kind
using a single-platform archive; it is not a signed production artifact.

## Failure symptoms and production limits

- 401 means authentication failed (for example wrong audience or a
  deleted bound Pod). 403 means an authenticated principal is not
  authorized. A connection timeout is neither, so the rehearsal fails
  instead of counting it as an expected denial.
- A mounted Secret is eventually consistent; wait for actual refresh.
  A Secret exposed only as an environment variable requires replacing
  the Pod or a different application reload design. Do not use a
  `subPath` mount for automatic rotation. Never print Secret contents.
- A projected token is refreshed by kubelet before expiration; this drill
  verifies bounded identity and deletion invalidation, not timed kubelet
  token renewal or clock-expiration behavior.
- The synthetic application recipient is represented by TokenReview;
  there is no external cloud workload federation, Vault, CSI Secrets Store,
  KMS encryption-at-rest configuration, real credentials or production
  rollout. Production rotation must coordinate the upstream credential
  issuer, overlap/revoke safely, and verify real downstream consumers.
  Kubernetes Secrets are not encrypted simply because they are base64.

References: [ServiceAccounts](https://kubernetes.io/docs/concepts/security/service-accounts/),
[Projected volumes](https://kubernetes.io/docs/concepts/storage/projected-volumes/),
[Secrets](https://kubernetes.io/docs/concepts/configuration/secret/).

## Interview answer

> I avoid default broad credentials by explicitly projecting short-lived,
> audience-bound ServiceAccount tokens and narrowly scoping RBAC. I check
> the real API responses, separate authentication from authorization, and
> use TokenReview to prove the bound identity becomes invalid when its Pod
> is deleted. I verify that a mounted Secret refreshes while an existing
> environment variable is a snapshot; the replacement workload reads the
> rotated value. In production I also integrate independent identity and
> secret issuers, protect storage, avoid logging credentials, and test
> rotation safely with the actual downstream systems.
