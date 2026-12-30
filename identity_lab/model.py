"""Synthetic workload fixtures and strict API result checks (no credentials in evidence)."""
import base64
import json
from urllib.parse import urlsplit

NS = "identity-lab"
OTHER = "identity-control"
SA = "reader"
POD = "identity-reader"
AUDIENCE = "https://identity.platform-lab.example"
WRONG_AUDIENCE = "https://unrelated.platform-lab.example"
SUBJECT = f"system:serviceaccount:{NS}:{SA}"
IMAGE = "busybox:1.37.0"
SECRET = "rotation-fixture"

def resource(kind, name, namespace=None, **fields):
    group = "rbac.authorization.k8s.io/v1" if kind in ("Role", "RoleBinding") else "v1"
    metadata = {"name": name}
    if namespace:
        metadata["namespace"] = namespace
    return {"apiVersion": group, "kind": kind, "metadata": metadata, **fields}

def fixtures():
    return [
        resource("Namespace", NS), resource("Namespace", OTHER),
        resource("ServiceAccount", SA, NS, automountServiceAccountToken=False),
        resource("ConfigMap", "allowed", NS, data={"marker": "local-positive"}),
        resource("ConfigMap", "other", NS, data={"marker": "local-negative"}),
        resource("ConfigMap", "allowed", OTHER, data={"marker": "cross-namespace"}),
        resource("Role", "reader", NS, rules=[{"apiGroups": [""], "resources": ["configmaps"],
                                             "resourceNames": ["allowed"], "verbs": ["get"]}]),
        resource("RoleBinding", "reader", NS,
                 roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "reader"},
                 subjects=[{"kind": "ServiceAccount", "name": SA, "namespace": NS}]),
    ]

def secret(value, version=None):
    obj = resource("Secret", SECRET, NS, type="Opaque", data={
        "credential": base64.b64encode(value.encode()).decode()})
    if version is not None:
        obj["metadata"]["resourceVersion"] = version
    return obj

def pod():
    return resource("Pod", POD, NS, spec={
        "serviceAccountName": SA, "automountServiceAccountToken": False, "restartPolicy": "Never",
        "securityContext": {"runAsNonRoot": True, "runAsUser": 65534,
                            "runAsGroup": 65534, "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [{
            "name": "reader", "image": IMAGE, "imagePullPolicy": "Never",
            "command": ["sleep", "3600"],
            "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}},
            "volumeMounts": [{"name": "identity", "mountPath": "/identity", "readOnly": True},
                             {"name": "credential", "mountPath": "/credential", "readOnly": True}],
            "env": [{"name": "LAB_CREDENTIAL", "valueFrom": {"secretKeyRef": {"name": SECRET,
                                                                              "key": "credential"}}}],
            "resources": {"requests": {"cpu": "10m", "memory": "16Mi"},
                          "limits": {"cpu": "100m", "memory": "64Mi"}},
        }],
        "volumes": [
            {"name": "identity", "projected": {"defaultMode": 292, "sources": [
                {"serviceAccountToken": {"path": "api", "expirationSeconds": 600}},
                {"serviceAccountToken": {"path": "application", "audience": AUDIENCE, "expirationSeconds": 600}},
            ]}},
            {"name": "credential", "secret": {"secretName": SECRET, "defaultMode": 292}},
        ],
    })

def claims(token):
    """Decode only for structure; the TokenReview API is the trust authority."""
    try:
        if not isinstance(token, str) or len(token.split(".")) != 3:
            raise ValueError
        part = token.split(".")[1]
        obj = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except (ValueError, TypeError, UnicodeError):
        raise ValueError("malformed projected credential") from None

def bound_claims(token, uid, audience=None):
    obj = claims(token)
    try:
        info = obj["kubernetes.io"]
        aud = obj["aud"]
        exp, iat = obj["exp"], obj["iat"]
        valid = (obj["sub"] == SUBJECT and info["namespace"] == NS
                 and info["serviceaccount"]["name"] == SA and info["pod"]["name"] == POD
                 and info["pod"]["uid"] == uid and isinstance(aud, list) and len(aud) > 0
                 and all(isinstance(x, str) for x in aud)
                 and type(exp) is int and type(iat) is int and exp > iat
                 and (audience is None or aud == [audience]))
        if not valid:
            raise ValueError
        return {"audiences": aud, "lifetimeSeconds": exp-iat}
    except (KeyError, TypeError, ValueError):
        raise ValueError("credential is not bound to expected workload") from None

def valid_review(status, *, audience):
    return (isinstance(status, dict) and status.get("authenticated") is True
            and isinstance(status.get("user"), dict) and status["user"].get("username") == SUBJECT
            and isinstance(status.get("audiences"), list) and audience in status["audiences"])

def rejected_review(status):
    # API serialization may omit false. The caller must first verify that
    # this is a successful TokenReview response with an actual status object.
    if not isinstance(status, dict) or status.get("authenticated", False) is not False:
        return False
    if status.get("user") or status.get("audiences"):
        return False
    error = status.get("error", "")
    if not isinstance(error, str):
        return False
    # Reject infrastructure/transport errors rather than counting them as
    # evidence of token rejection.
    return not error or (
        any(word in error.lower() for word in ("invalid", "audience", "expired", "bound", "deleted", "not found"))
        and not any(word in error.lower() for word in ("timeout", "connection", "unavailable", "webhook"))
    )

def api_outcome(code, body, expected):
    if not isinstance(body, dict):
        return False
    if expected == "allowed":
        return code == 200 and body.get("kind") == "ConfigMap" and body.get("data") == {"marker": "local-positive"}
    if expected == "forbidden":
        return (code == 403 and body.get("reason") == "Forbidden"
                and isinstance(body.get("message"), str) and SUBJECT in body["message"])
    if expected == "unauthorized":
        return code == 401 and body.get("reason") == "Unauthorized"
    return False

def loopback_endpoint(server):
    p = urlsplit(server)
    if p.scheme != "https" or p.hostname not in {"127.0.0.1", "::1", "localhost"} or p.path not in ("", "/") or p.username or p.password or p.query or p.fragment:
        raise ValueError("API endpoint is not a private loopback kind endpoint")
    return server.rstrip("/")
