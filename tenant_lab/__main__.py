"""Rehearse tenant isolation only in a fresh private disposable kind cluster."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import uuid

from .model import (
    TENANTS, NODE_IMAGE, namespace, controls, policies, pod, admission_fixtures,
    network_observation, denied_response,
)

ROOT = Path(__file__).resolve().parents[1]


class Lab:
    def __init__(self, temp, report):
        self.temp = Path(temp)
        self.config = self.temp / "kubeconfig"
        self.name = "tenancy-" + uuid.uuid4().hex[:12]
        self.context = "kind-" + self.name
        self.tag = self.name.removeprefix("tenancy-")
        self.image = "localhost/tenant-catalog:" + self.tag
        self.env = dict(os.environ, KUBECONFIG=str(self.config))
        self.report = report
        self.created = False
        self.built = False

    def run(self, *args, timeout=120, capture=False, data=None, check=True):
        if not capture:
            print("+", " ".join(map(str, args)), flush=True)
        return subprocess.run(args, cwd=ROOT, env=self.env, timeout=timeout, check=check,
                              input=data, text=True, capture_output=capture)

    def kube(self, *args, ns=None, timeout=90, capture=False, data=None, check=True):
        prefix = ["kubectl", "--kubeconfig", str(self.config), "--context", self.context]
        if ns is not None:
            prefix += ["-n", ns]
        return self.run(*prefix, *args, timeout=timeout, capture=capture, data=data, check=check)

    def get(self, *args, ns=None):
        return json.loads(self.kube("get", *args, "-o", "json", ns=ns, capture=True).stdout)

    def apply(self, obj):
        self.kube("apply", "-f", "-", data=json.dumps(obj))

    def wait(self, description, predicate, timeout=100):
        deadline = monotonic() + timeout
        while True:
            if predicate():
                return
            if monotonic() >= deadline:
                raise RuntimeError(description + " did not reach its gate")
            sleep(3)

    def setup(self):
        self.run("docker", "build", "--build-arg", "MODULE=catalog-service", "-t", self.image, ".", timeout=300)
        self.built = True
        self.created = True
        self.run("kind", "create", "cluster", "--name", self.name, "--image", NODE_IMAGE,
                 "--kubeconfig", str(self.config), "--wait", "120s", timeout=300)
        self.run("kind", "load", "docker-image", "--name", self.name, self.image, timeout=180)
        self.kube("rollout", "status", "daemonset/kindnet", "--timeout=90s", ns="kube-system", timeout=110)
        self.report["cluster"] = self.name
        self.report["nodeImage"] = NODE_IMAGE
        self.run("javac", "--release", "21", "-d", str(self.temp), str(ROOT / "tenant_lab/TenantProbe.java"))
        self.catalog_pods = {}
        self.catalog_ips = {}
        for ns in TENANTS:
            self.apply(namespace(ns))
            for obj in controls(ns):
                self.apply(obj)
            self.wait("quota status", lambda: "requests.cpu" in self.get("resourcequota", "tenant-budget", ns=ns)
                      .get("status", {}).get("hard", {}))
            values = self.temp / (ns + ".json")
            values.write_text(json.dumps({
                "nameOverride": "tenant-catalog", "replicaCount": 1,
                "image": {"registry": "localhost", "repository": "tenant-catalog", "tag": self.tag},
                "resources": {"requests": {"cpu": "100m", "memory": "256Mi"},
                              "limits": {"cpu": "500m", "memory": "512Mi"}},
                "autoscaling": {"enabled": False}, "podDisruptionBudget": {"enabled": False},
                # The lab's stricter namespace policies replace the chart ingress policy here ONLY.
                "networkPolicy": {"enabled": False}, "service": {"type": "ClusterIP"},
            }))
            self.run("helm", "upgrade", "--install", "tenant-catalog", "deploy/helm/platform-service",
                     "--namespace", ns, "--kubeconfig", str(self.config), "--kube-context", self.context,
                     "--values", str(values), "--wait", "--timeout", "180s", timeout=210)
            self.kube("create", "configmap", "tenant-probe-driver",
                      "--from-file=" + str(self.temp / "TenantProbe.class"), ns=ns)
            self.apply(pod(ns, self.image))
            self.kube("wait", "--for=condition=Ready", "pod/tenant-probe", "--timeout=90s", ns=ns, timeout=110)
            pods = self.get("pods", "-l", "app.kubernetes.io/name=tenant-catalog", ns=ns)["items"]
            if len(pods) != 1:
                raise RuntimeError("expected one tenant catalog pod")
            self.catalog_pods[ns] = pods[0]["metadata"]["name"]
            self.catalog_ips[ns] = pods[0]["status"]["podIP"]
            self.wait("quota tracks both pods", lambda: self.get("resourcequota", "tenant-budget", ns=ns)
                      .get("status", {}).get("used", {}).get("pods") == "2")
            for name in ("tenant-probe", self.catalog_pods[ns]):
                self.kube("exec", name, "--", "test", "!", "-e",
                          "/var/run/secrets/kubernetes.io/serviceaccount/token", ns=ns)
                self.report["tokenless"].append({"namespace": ns, "pod": name})

    def probe(self, source, destination):
        p = self.kube("exec", "tenant-probe", "--", "java", "-cp", "/probe", "TenantProbe",
                      self.catalog_ips[destination], ns=source, timeout=25, capture=True, check=False)
        outcome = network_observation(p.stdout, p.returncode)
        if outcome == "UNKNOWN":
            raise RuntimeError(f"unknown probe result: {source} -> {destination}: {p.stdout} {p.stderr}")
        return outcome

    def matrix(self):
        return [{"source": source, "destination": dest, "result": self.probe(source, dest)}
                for source in TENANTS for dest in TENANTS]

    def network(self):
        expected = lambda rows, isolated: all(
            row["result"] == ("TIMEOUT" if isolated and row["source"] != row["destination"] else "HTTP_200")
            for row in rows
        ) and len(rows) == 4
        self.report["baselineNetwork"] = self.matrix()
        if not expected(self.report["baselineNetwork"], False):
            raise RuntimeError("positive control failed before isolation")
        for ns in TENANTS:
            for obj in policies(ns):
                self.apply(obj)
        # Policy convergence is asynchronous; require three full consecutive
        # matrices, not a single transient timeout. Other probe failures are fatal.
        streak = 0
        deadline = monotonic() + 100
        while monotonic() < deadline:
            rows = self.matrix()
            self.report["networkObservations"].append(rows)
            print(json.dumps(rows), flush=True)
            streak = streak + 1 if expected(rows, True) else 0
            if streak == 3:
                self.report["verifiedNetwork"] = rows
                return
            sleep(3)
        raise RuntimeError("cross-tenant traffic was not consistently blocked with both local controls healthy")

    def rbac(self):
        for ns, other in ((TENANTS[0], TENANTS[1]), (TENANTS[1], TENANTS[0])):
            identity = "--as=system:serviceaccount:" + ns + ":tenant-reader"
            allowed = self.kube(identity, "get", "configmap", "tenant-info", "-o", "json", ns=ns, capture=True)
            if json.loads(allowed.stdout)["data"]["tenant"] != ns:
                raise RuntimeError("did not return own tenant data")
            self.report["rbac"].append({"namespace": ns, "check": "own-configmap-get", "result": "allowed"})
            for scope, resource_type, name, label in (
                (other, "configmap", "tenant-info", "cross-tenant"),
                (ns, "configmap", "private-info", "other-configmap"),
                (ns, "secrets", None, "secrets-list"),
            ):
                args = [identity, "get", resource_type] + ([name] if name else [])
                response = self.kube(*args, ns=scope, capture=True, check=False)
                if not denied_response(response.returncode, response.stderr, "tenant-reader", resource_type.rstrip("s")):
                    raise RuntimeError("RBAC did not deny expected request: " + response.stderr)
                self.report["rbac"].append({"namespace": ns, "check": label, "result": "denied"})
            # An actual server-side dry-run creation (not merely an auth can-i query).
            response = self.kube(identity, "create", "--dry-run=server", "-f", "-", ns=ns,
                                 data=json.dumps(admission_fixtures(ns, self.image)["defaults"]),
                                 capture=True, check=False)
            if not denied_response(response.returncode, response.stderr, "tenant-reader", "pods", "create"):
                raise RuntimeError("RBAC did not deny pod creation: " + response.stderr)
            self.report["rbac"].append({"namespace": ns, "check": "pod-create", "result": "denied"})

    def admission(self):
        for ns in TENANTS:
            fixtures = admission_fixtures(ns, self.image)
            normal = self.kube("create", "--dry-run=server", "-f", "-", "-o", "json",
                               data=json.dumps(fixtures["defaults"]), ns=ns, capture=True)
            resources = json.loads(normal.stdout)["spec"]["containers"][0]["resources"]
            expected = {"requests": {"cpu": "50m", "memory": "64Mi"},
                        "limits": {"cpu": "200m", "memory": "256Mi"}}
            if resources != expected:
                raise RuntimeError("LimitRange did not default omitted resources")
            self.report["admission"].append({"namespace": ns, "check": "defaults", "result": "allowed", "resources": resources})
            for name, markers in (("podSecurity", ("podsecurity", "privileged")),
                                  ("quota", ("exceeded quota", "tenant-budget")),
                                  ("limit", ("maximum cpu", "limit"))):
                response = self.kube("create", "--dry-run=server", "-f", "-", ns=ns,
                                     data=json.dumps(fixtures[name]), capture=True, check=False)
                if not denied_response(response.returncode, response.stderr, *markers):
                    raise RuntimeError(f"{name} was not refused by the expected control: {response.stderr}")
                self.report["admission"].append({"namespace": ns, "check": name, "result": "denied",
                                                 "reason": response.stderr.strip()})
            if self.get("resourcequota", "tenant-budget", ns=ns)["status"]["used"]["pods"] != "2":
                raise RuntimeError("admission fixtures changed live pod count")

    def exercise(self):
        self.setup()
        self.network()
        self.rbac()
        self.admission()

    def cleanup(self):
        errors = []
        if self.created:
            try:
                self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", str(self.config), timeout=180)
            except Exception as exc:
                errors.append(str(exc))
        if self.built:
            try:
                self.run("docker", "image", "rm", self.image, timeout=120)
            except Exception as exc:
                errors.append(str(exc))
        self.report["cleanupErrors"] = errors
        return not errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    # Never overwrite an older rehearsal report.
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"status": "failed", "tokenless": [], "networkObservations": [], "rbac": [], "admission": []}
    with tempfile.TemporaryDirectory(prefix="tenancy-lab-") as temp:
        lab = Lab(temp, report)
        try:
            lab.exercise()
            report["status"] = "passed"
        except Exception as exc:
            report["error"] = str(exc)
            print(str(exc), file=sys.stderr)
        finally:
            if not lab.cleanup():
                report["status"] = "failed"
            (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        return 1
    print("Tenant boundaries verified: network, RBAC, tokenless pods, resource and security admission.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
