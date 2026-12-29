"""Generate namespace-scoped native Kubernetes admission policy from lab release evidence."""
import json
import re

DOMAIN = "platform-lab.example"
STAGE = DOMAIN + "/policy-stage"
OWNER = DOMAIN + "/owner"
OWNER_VALUE = "platform-team"
POLICIES = {"Pod": "approved-pods." + DOMAIN, "Deployment": "approved-deployments." + DOMAIN}
REQUIRED_NEGATIVES = {
    "untrusted-signing-key", "wrong-source-commit", "modified-sbom",
    "mutable-tag", "unsigned-tag-substitution", "invalid-helm-digest",
}
IMAGE = re.compile(r"127\.0\.0\.1:([1-9][0-9]{0,4})/platform/catalog@sha256:[0-9a-f]{64}\Z")

def approved_image(report, commit):
    """Accept only evidence from this checkout's successful supply-chain job."""
    if not isinstance(report, dict) or not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("invalid report or checkout commit")
    ref = report.get("imageRef")
    match = IMAGE.fullmatch(ref) if isinstance(ref, str) else None
    if not match or int(match.group(1)) > 65535:
        raise ValueError("expected the lab registry's exact OCI digest")
    expected = report.get("expected")
    if (not isinstance(expected, dict) or expected.get("commit") != commit
            or expected.get("repository") != ref.split("@")[0]
            or expected.get("digest") != ref.split("@sha256:")[1]
            or report.get("status") != "passed" or report.get("cleanupErrors") != []
            or report.get("renderedImage") != ref
            or any(report.get(k) is not True for k in (
                "positiveSignatureAndProvenance", "digestSurvivesTagSubstitution",
                "verifiedContainerReady"))):
        raise ValueError("supply-chain evidence is incomplete or from another revision")
    negatives = report.get("negativeChecks")
    if (not isinstance(negatives, list) or len(negatives) != len(REQUIRED_NEGATIVES)
            or any(not isinstance(row, dict) or row.get("result") != "denied"
                   or not isinstance(row.get("check"), str) for row in negatives)
            or {row["check"] for row in negatives} != REQUIRED_NEGATIVES):
        raise ValueError("negative release checks incomplete")
    return ref

def policies(ref):
    if not isinstance(ref, str) or not IMAGE.fullmatch(ref):
        raise ValueError("invalid image reference")
    literal = json.dumps(ref)
    for kind, name in POLICIES.items():
        pod = kind == "Pod"
        spec = "object.spec" if pod else "object.spec.template.spec"
        meta = "object.metadata" if pod else "object.spec.template.metadata"
        checks = [
            {"expression": f"{spec}.containers.all(c, c.image == {literal})",
             "message": "platform policy: unapproved container image"},
            {"expression": f"!has({spec}.initContainers) || {spec}.initContainers.all(c, c.image == {literal})",
             "message": "platform policy: unapproved init container image"},
            {"expression": f"has({meta}.labels) && '{OWNER}' in {meta}.labels && {meta}.labels['{OWNER}'] == '{OWNER_VALUE}'",
             "message": "platform policy: missing or unauthorized owner"},
        ]
        if pod:
            checks.append({"expression": f"!has({spec}.ephemeralContainers) || {spec}.ephemeralContainers.all(c, c.image == {literal})",
                           "message": "platform policy: unapproved ephemeral container image"})
        yield {
            "apiVersion": "admissionregistration.k8s.io/v1", "kind": "ValidatingAdmissionPolicy",
            "metadata": {"name": name},
            "spec": {"failurePolicy": "Fail", "matchConstraints": {"resourceRules": [{
                "apiGroups": [""] if pod else ["apps"], "apiVersions": ["v1"],
                "operations": ["CREATE", "UPDATE"],
                "resources": ["pods", "pods/ephemeralcontainers"] if pod else ["deployments"],
                "scope": "Namespaced"}]}, "validations": checks}
        }

def bindings():
    for policy in POLICIES.values():
        for stage, action in (("warn", "Warn"), ("enforce", "Deny")):
            yield {
                "apiVersion": "admissionregistration.k8s.io/v1", "kind": "ValidatingAdmissionPolicyBinding",
                "metadata": {"name": stage + "-" + policy},
                "spec": {"policyName": policy, "validationActions": [action, "Audit"],
                         "matchResources": {"namespaceSelector": {"matchLabels": {STAGE: stage}}}}
            }

def workload(kind, ns, ref, name="candidate"):
    labels = {"app": name, OWNER: OWNER_VALUE}
    spec = {"containers": [{"name": "catalog", "image": ref}], "automountServiceAccountToken": False}
    if kind == "Pod":
        # A scheduling gate makes the real update fixture safe: no image pull.
        spec["schedulingGates"] = [{"name": DOMAIN + "/hold"}]
        return {"apiVersion": "v1", "kind": kind,
                "metadata": {"name": name, "namespace": ns, "labels": labels}, "spec": spec}
    if kind == "Deployment":
        return {"apiVersion": "apps/v1", "kind": kind,
                "metadata": {"name": name, "namespace": ns}, "spec": {
                    "replicas": 0, "selector": {"matchLabels": {"app": name}},
                    "template": {"metadata": {"labels": labels}, "spec": spec}}}
    raise ValueError("unsupported workload")
