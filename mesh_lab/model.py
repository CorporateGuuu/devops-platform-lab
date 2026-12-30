"""Disposable Istio mesh fixtures and strict measurement classifiers."""
import math
import re

ISTIO_VERSION = "1.32.2"
CHART_REPO = "https://blob.istio.io/istio-release/charts"
MESH = "mesh-demo"
PLAIN = "mesh-plain"
SERVER = "mesh-api"
CONTROL = "plain-api"
SERVER_IMAGE = "busybox:1.37.0"
CLIENT_IMAGE = "curlimages/curl:8.12.1"
PRINCIPAL = f"cluster.local/ns/{MESH}/sa/approved"
PUBLIC = "mesh-public-v1"
PRIVATE = "mesh-private-v1"

def resource(kind, name, ns=None, *, api="v1", labels=None, **fields):
    meta = {"name": name}
    if ns:
        meta["namespace"] = ns
    if labels:
        meta["labels"] = labels
    return {"apiVersion": api, "kind": kind, "metadata": meta, **fields}

def account(name, ns):
    return resource("ServiceAccount", name, ns, automountServiceAccountToken=False)

def server(name, ns):
    return resource("Pod", name, ns, labels={"app": name}, spec={
        "serviceAccountName": name, "automountServiceAccountToken": False,
        "containers": [{
            "name": "app", "image": SERVER_IMAGE, "imagePullPolicy": "Never",
            "command": ["sh", "-ec", f"mkdir -p /tmp/www; printf '%s\\n' '{PUBLIC}' > /tmp/www/public; "
                        f"printf '%s\\n' '{PRIVATE}' > /tmp/www/private; "
                        "exec httpd -f -p 8080 -h /tmp/www"],
            "ports": [{"name": "http", "containerPort": 8080}],
            "readinessProbe": {"httpGet": {"path": "/public", "port": 8080}, "periodSeconds": 2},
        }],
    })

def service(name, ns):
    return resource("Service", name, ns, spec={"selector": {"app": name}, "ports": [
        {"name": "http", "port": 8080, "targetPort": "http", "protocol": "TCP"}
    ]})

def client(name, ns, sa):
    return resource("Pod", name, ns, labels={"app": name}, spec={
        "serviceAccountName": sa, "automountServiceAccountToken": False,
        "containers": [{"name": "curl", "image": CLIENT_IMAGE, "imagePullPolicy": "Never",
                        "command": ["sleep", "3600"]}],
    })

def fixtures():
    return [
        resource("Namespace", MESH, labels={"istio-injection": "enabled"}),
        resource("Namespace", PLAIN, labels={"istio-injection": "disabled"}),
        account(SERVER, MESH), account(CONTROL, PLAIN),
        account("approved", MESH), account("untrusted", MESH), account("plain", PLAIN),
        server(SERVER, MESH), service(SERVER, MESH),
        server(CONTROL, PLAIN), service(CONTROL, PLAIN),
        client("approved-client", MESH, "approved"), client("untrusted-client", MESH, "untrusted"),
        client("plain-client", PLAIN, "plain"),
    ]

def peer(mode):
    if mode not in {"PERMISSIVE", "STRICT"}:
        raise ValueError("invalid exercise mode")
    return resource("PeerAuthentication", "mesh-api-mtls", MESH, api="security.istio.io/v1",
                    spec={"selector": {"matchLabels": {"app": SERVER}}, "mtls": {"mode": mode}})

def authorization():
    return resource("AuthorizationPolicy", "mesh-api-approved-get", MESH, api="security.istio.io/v1",
                    spec={"selector": {"matchLabels": {"app": SERVER}}, "action": "ALLOW",
                          "rules": [{"from": [{"source": {"principals": [PRINCIPAL]}}],
                                     "to": [{"operation": {"methods": ["GET"], "paths": ["/public"]}}]}]})

def classify(returncode, stdout, expected):
    """Only precise HTTP, proxy RBAC, or connection-reset outcomes qualify."""
    body, sep, code = stdout.rpartition("\n")
    if not sep:
        return False
    code = code.strip()
    body = body.strip()
    if expected == "public":
        return returncode == 0 and code == "200" and body == PUBLIC
    if expected == "private":
        return returncode == 0 and code == "200" and body == PRIVATE
    if expected == "rbac":
        return returncode == 0 and code == "403" and body == "RBAC: access denied"
    if expected == "plaintext-rejected":
        return returncode in {52, 56} and code == "000" and not body
    return False

LABEL = re.compile(r'([a-zA-Z_][a-zA-Z_0-9]*)="((?:\\.|[^"\\])*)"')
SAMPLE = re.compile(r'^istio_requests_total\{(.*)\}\s+([0-9eE+.\-]+)(?:\s+\d+)?$')

def mutual_tls_approved_total(metrics):
    """Read only destination-reported 200s with the exact authenticated principal."""
    total = 0.0
    for line in metrics.splitlines():
        match = SAMPLE.fullmatch(line.strip())
        if not match:
            continue
        labels = dict(LABEL.findall(match.group(1)))
        if (labels.get("reporter") != "destination"
                or labels.get("connection_security_policy") != "mutual_tls"
                or labels.get("source_principal") not in {PRINCIPAL, "spiffe://" + PRINCIPAL}
                or labels.get("destination_service_name") != SERVER
                or labels.get("destination_service_namespace") != MESH
                or labels.get("response_code") != "200"):
            continue
        value = float(match.group(2))
        if not math.isfinite(value) or value < 0:
            raise ValueError("invalid telemetry counter")
        total += value
    return total
