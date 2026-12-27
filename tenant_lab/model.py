"""Build restrictive lab-only namespace policy and admission fixtures."""
from copy import deepcopy

TENANTS = ("tenant-alpha", "tenant-bravo")
CATALOG_LABEL = {"app.kubernetes.io/name": "tenant-catalog"}
PROBE_LABEL = {"role": "tenant-probe"}
PSS_VERSION = "v1.37"
NODE_IMAGE = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"


def require_tenant(namespace):
    if namespace not in TENANTS:
        raise ValueError("only the two fixed disposable namespaces are allowed")
    return namespace


def resource(api, kind, name, namespace=None, **fields):
    obj = {"apiVersion": api, "kind": kind, "metadata": {"name": name}, **fields}
    if namespace is not None:
        obj["metadata"]["namespace"] = require_tenant(namespace)
    return obj


def namespace(name):
    obj = resource("v1", "Namespace", require_tenant(name))
    obj["metadata"]["labels"] = {
        f"pod-security.kubernetes.io/{mode}": "restricted"
        for mode in ("enforce", "audit", "warn")
    }
    obj["metadata"]["labels"].update({
        f"pod-security.kubernetes.io/{mode}-version": PSS_VERSION
        for mode in ("enforce", "audit", "warn")
    })
    return obj


def controls(ns):
    """Quota/limit admission and single-object read-only RBAC."""
    require_tenant(ns)
    return [
        resource("v1", "ResourceQuota", "tenant-budget", ns, spec={"hard": {
            "pods": "5", "requests.cpu": "700m", "requests.memory": "1Gi",
            "limits.cpu": "2", "limits.memory": "2Gi",
        }}),
        resource("v1", "LimitRange", "tenant-container", ns, spec={"limits": [{
            "type": "Container", "max": {"cpu": "1", "memory": "1Gi"},
            "default": {"cpu": "200m", "memory": "256Mi"},
            "defaultRequest": {"cpu": "50m", "memory": "64Mi"},
        }]}),
        resource("v1", "ServiceAccount", "tenant-reader", ns, automountServiceAccountToken=False),
        resource("v1", "ConfigMap", "tenant-info", ns, data={"tenant": ns}),
        resource("v1", "ConfigMap", "private-info", ns, data={"example": "synthetic"}),
        resource("rbac.authorization.k8s.io/v1", "Role", "tenant-info-reader", ns, rules=[{
            "apiGroups": [""], "resources": ["configmaps"], "resourceNames": ["tenant-info"], "verbs": ["get"],
        }]),
        resource("rbac.authorization.k8s.io/v1", "RoleBinding", "tenant-info-reader", ns,
                 subjects=[{"kind": "ServiceAccount", "name": "tenant-reader", "namespace": ns}],
                 roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "tenant-info-reader"}),
    ]


def policies(ns):
    """Default-deny both directions; only local labeled probes may reach local catalogs.

    No namespaceSelector means the selected peer pods must be in the same namespace.
    Direct pod-IP tests intentionally do not need DNS egress.
    """
    require_tenant(ns)
    port = [{"protocol": "TCP", "port": 8080}]
    return [
        resource("networking.k8s.io/v1", "NetworkPolicy", "default-deny", ns, spec={
            "podSelector": {}, "policyTypes": ["Ingress", "Egress"], "ingress": [], "egress": [],
        }),
        resource("networking.k8s.io/v1", "NetworkPolicy", "catalog-from-probe", ns, spec={
            "podSelector": {"matchLabels": CATALOG_LABEL}, "policyTypes": ["Ingress"],
            "ingress": [{"from": [{"podSelector": {"matchLabels": PROBE_LABEL}}], "ports": port}],
        }),
        resource("networking.k8s.io/v1", "NetworkPolicy", "probe-to-catalog", ns, spec={
            "podSelector": {"matchLabels": PROBE_LABEL}, "policyTypes": ["Egress"],
            "egress": [{"to": [{"podSelector": {"matchLabels": CATALOG_LABEL}}], "ports": port}],
        }),
    ]


def pod(ns, image, name="tenant-probe", driver=True):
    require_tenant(ns)
    c = {
        "name": "probe", "image": image, "imagePullPolicy": "IfNotPresent",
        "command": ["sleep", "900"],
        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]}},
        "resources": {"requests": {"cpu": "50m", "memory": "64Mi"},
                      "limits": {"cpu": "200m", "memory": "256Mi"}},
    }
    spec = {"serviceAccountName": "tenant-reader", "automountServiceAccountToken": False,
            "restartPolicy": "Never", "securityContext": {"runAsNonRoot": True, "runAsUser": 10001,
            "seccompProfile": {"type": "RuntimeDefault"}}, "containers": [c]}
    if driver:
        c["volumeMounts"] = [{"name": "driver", "mountPath": "/probe", "readOnly": True},
                             {"name": "tmp", "mountPath": "/tmp"}]
        spec["volumes"] = [{"name": "driver", "configMap": {"name": "tenant-probe-driver"}},
                           {"name": "tmp", "emptyDir": {}}]
    obj = resource("v1", "Pod", name, ns, spec=spec)
    obj["metadata"]["labels"] = dict(PROBE_LABEL) if driver else {"role": "admission-fixture"}
    return obj


def admission_fixtures(ns, image):
    """Server-side dry-run only; even an unexpected acceptance must start no pod."""
    normal = pod(ns, image, "would-use-defaults", driver=False)
    normal["spec"]["containers"][0].pop("resources")
    privileged = pod(ns, image, "would-be-privileged", driver=False)
    # Use a structurally valid privileged fixture, so Pod Security Admission
    # (rather than ordinary API validation) has to reject the dry-run.
    privileged["spec"]["containers"][0]["securityContext"].update({
        "privileged": True, "allowPrivilegeEscalation": True,
    })
    over_quota = pod(ns, image, "would-exceed-quota", driver=False)
    over_quota["spec"]["containers"][0]["resources"] = {
        "requests": {"cpu": "650m", "memory": "64Mi"}, "limits": {"cpu": "650m", "memory": "256Mi"},
    }
    over_limit = pod(ns, image, "would-exceed-limit", driver=False)
    over_limit["spec"]["containers"][0]["resources"]["limits"]["cpu"] = "1500m"
    return deepcopy({"defaults": normal, "podSecurity": privileged, "quota": over_quota, "limit": over_limit})


def network_observation(output, returncode):
    """Only the exact expected outcome is evidence; an arbitrary failure is unknown."""
    if returncode == 0 and output.strip() in {"HTTP_200", "TIMEOUT"}:
        return output.strip()
    return "UNKNOWN"


def denied_response(returncode, stderr, *markers):
    """Require a refusal with all expected identifying markers."""
    msg = stderr.lower()
    return returncode != 0 and "forbidden" in msg and all(m.lower() in msg for m in markers)
