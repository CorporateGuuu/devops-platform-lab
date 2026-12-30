"""Real Istio sidecar mTLS and identity-based authorization rehearsal."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from .model import (ISTIO_VERSION, CHART_REPO, MESH, PLAIN, SERVER, CONTROL, SERVER_IMAGE,
                    CLIENT_IMAGE, PRINCIPAL, fixtures, peer, authorization, classify,
                    mutual_tls_approved_total)

class Lab:
    def __init__(self, directory, report):
        self.dir = Path(directory)
        self.name = "mesh-" + uuid.uuid4().hex[:10]
        self.config = str(self.dir / "kubeconfig")
        self.report = report
        self.started = False

    def run(self, *args, data=None, check=True, timeout=120):
        result = subprocess.run(args, input=json.dumps(data) if data is not None else None,
                                text=True, capture_output=True, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError(f"{args[0]} operation failed: {result.stderr[-1800:]}")
        return result

    def kube(self, *args, **kwargs):
        return self.run("kubectl", "--kubeconfig", self.config, "--context", "kind-" + self.name,
                        *args, **kwargs)

    def helm(self, *args, **kwargs):
        return self.run("helm", "--kubeconfig", self.config, "--kube-context", "kind-" + self.name,
                        *args, **kwargs)

    def check(self, label, condition):
        if not condition:
            raise RuntimeError("verification failed: " + label)
        self.report["checks"].append(label)
        print(label + ": passed", flush=True)

    def apply(self, obj):
        self.kube("apply", "-f", "-", data=obj)

    def setup(self):
        self.started = True
        self.run("kind", "create", "cluster", "--name", self.name, "--kubeconfig", self.config,
                 "--wait", "120s", timeout=300)
        platform = self.kube("get", "nodes", "-o",
                             "jsonpath={.items[0].status.nodeInfo.operatingSystem}/{.items[0].status.nodeInfo.architecture}").stdout.strip()
        if platform not in {"linux/amd64", "linux/arm64"}:
            raise RuntimeError("unsupported kind platform")
        # Pull on host, save the exact node platform, import into kind. Avoid
        # partial multi-architecture archives and unsolicited registry mirrors.
        for image in (SERVER_IMAGE, CLIENT_IMAGE, f"docker.io/istio/pilot:{ISTIO_VERSION}",
                      f"docker.io/istio/proxyv2:{ISTIO_VERSION}"):
            print("preload " + image, flush=True)
            for attempt in range(3):
                result = self.run("docker", "pull", "--platform", platform, image, check=False, timeout=180)
                if result.returncode == 0:
                    break
                if attempt == 2:
                    raise RuntimeError("release image pull failed: " + image + ": " + result.stderr[-1000:])
                time.sleep(5)
            archive = self.dir / "image.tar"
            self.run("docker", "image", "save", "--platform", platform, "--output", str(archive), image, timeout=180)
            self.run("kind", "load", "image-archive", "--name", self.name, str(archive), timeout=180)
            archive.unlink()
        for chart in ("base", "istiod"):
            self.helm("pull", chart, "--repo", CHART_REPO, "--version", ISTIO_VERSION,
                      "--destination", str(self.dir), timeout=180)
        self.helm("install", "istio-base", str(self.dir / f"base-{ISTIO_VERSION}.tgz"),
                  "-n", "istio-system", "--create-namespace", "--set", "defaultRevision=default",
                  "--wait", "--timeout", "240s", timeout=260)
        self.helm("install", "istiod", str(self.dir / f"istiod-{ISTIO_VERSION}.tgz"),
                  "-n", "istio-system", "--set", "global.hub=docker.io/istio",
                  "--set", f"global.tag={ISTIO_VERSION}", "--set", "global.imagePullPolicy=IfNotPresent",
                  "--set", "meshConfig.trustDomain=cluster.local",
                  "--wait", "--timeout", "300s", timeout=320)
        self.kube("-n", "istio-system", "rollout", "status", "deployment/istiod", "--timeout=120s",
                  timeout=140)
        # Verify the actual control plane image rather than just the chart name.
        deployment = json.loads(self.kube("-n", "istio-system", "get", "deployment", "istiod", "-o", "json").stdout)
        images = [x["image"] for x in deployment["spec"]["template"]["spec"]["containers"]]
        self.check("pinned Istio control plane running", f"docker.io/istio/pilot:{ISTIO_VERSION}" in images)
        for obj in fixtures():
            self.apply(obj)
        for ns, name, mesh in ((MESH, SERVER, True), (MESH, "approved-client", True),
                               (MESH, "untrusted-client", True), (PLAIN, CONTROL, False),
                               (PLAIN, "plain-client", False)):
            self.kube("-n", ns, "wait", "--for=condition=Ready", "pod/" + name,
                      "--timeout=150s", timeout=165)
            obj = json.loads(self.kube("-n", ns, "get", "pod", name, "-o", "json").stdout)
            # Native sidecars may be expressed as restartable init containers.
            containers = obj["spec"].get("containers", []) + obj["spec"].get("initContainers", [])
            proxies = [c for c in containers if c["name"] == "istio-proxy"]
            proxy_ok = len(proxies) == 1 and proxies[0]["image"] == f"docker.io/istio/proxyv2:{ISTIO_VERSION}"
            self.check(name + (" injected sidecar" if mesh else " non-mesh control"),
                       proxy_ok if mesh else not proxies)
        self.address = f"http://{SERVER}.{MESH}.svc.cluster.local:8080"
        self.control = f"http://{CONTROL}.{PLAIN}.svc.cluster.local:8080"
        ip = self.kube("-n", MESH, "get", "pod", SERVER, "-o", "jsonpath={.status.podIP}").stdout.strip()
        if not ip:
            raise RuntimeError("server pod IP missing")
        self.direct = "http://" + ("[" + ip + "]" if ":" in ip else ip) + ":8080"

    def request(self, actor, address, path="/public", method="GET", spoof=False):
        ns = PLAIN if actor == "plain" else MESH
        args = ["-n", ns, "exec", actor + "-client", "-c", "curl", "--",
                "curl", "--no-proxy", "*", "--http1.1", "-sS", "--connect-timeout", "3",
                "--max-time", "7", "-X", method, "-w", "\\n%{http_code}"]
        if spoof:
            args.extend(["-H", f"x-forwarded-client-cert: URI=spiffe://{PRINCIPAL}"])
        args.append(address + path)
        return self.kube(*args, check=False, timeout=20)

    def matrix(self, phase, cases, timeout=90):
        """Require two consecutive complete matrices; propagation is not instant."""
        deadline = time.monotonic() + timeout
        consecutive = 0
        last = []
        while time.monotonic() < deadline:
            last = []
            for label, actor, addr, path, method, spoof, expected in cases:
                response = self.request(actor, addr, path, method, spoof)
                passed = classify(response.returncode, response.stdout, expected)
                last.append({"check": label, "expected": expected, "passed": passed,
                             "returnCode": response.returncode,
                             "httpCode": response.stdout.rpartition("\n")[2].strip()[:3]})
            consecutive = consecutive + 1 if all(x["passed"] for x in last) else 0
            if consecutive >= 2:
                self.report["matrices"][phase] = last
                for row in last:
                    self.check(phase + ": " + row["check"], row["passed"])
                return
            time.sleep(2)
        self.report["matrices"][phase] = last
        raise RuntimeError("matrix failed to converge: " + phase + ": " + json.dumps(last))

    def metrics(self):
        response = self.kube("-n", MESH, "exec", SERVER, "-c", "istio-proxy", "--",
                             "pilot-agent", "request", "GET", "stats/prometheus", timeout=30)
        return mutual_tls_approved_total(response.stdout)

    def exercise(self):
        self.setup()
        self.apply(peer("PERMISSIVE"))
        def case(label, actor, addr, result, path="/public", method="GET", spoof=False):
            return (label, actor, addr, path, method, spoof, result)
        controls = [case("plain control healthy", "plain", self.control, "public")]
        baseline = [
            case("approved mesh client", "approved", self.address, "public"),
            case("untrusted mesh client", "untrusted", self.address, "public"),
            case("plain client via service", "plain", self.address, "public"),
            case("plain client via direct Pod IP", "plain", self.direct, "public"),
            case("private endpoint exists", "approved", self.address, "private", "/private"),
        ] + controls
        self.matrix("permissive baseline", baseline)
        self.apply(peer("STRICT"))
        strict = [
            case("approved mTLS client", "approved", self.address, "public"),
            case("untrusted mTLS client before authorization", "untrusted", self.address, "public"),
            case("plain client refused via service", "plain", self.address, "plaintext-rejected"),
            case("plain client refused via Pod IP", "plain", self.direct, "plaintext-rejected"),
        ] + controls
        self.matrix("strict mTLS", strict)
        self.apply(authorization())
        enforced = [
            case("approved GET public permitted", "approved", self.address, "public"),
            case("untrusted principal denied", "untrusted", self.address, "rbac"),
            case("spoofed client identity header denied", "untrusted", self.address, "rbac", spoof=True),
            case("approved private path denied", "approved", self.address, "rbac", "/private"),
            case("approved POST denied", "approved", self.address, "rbac", method="POST"),
            case("plain client still refused", "plain", self.address, "plaintext-rejected"),
        ] + controls
        self.matrix("identity and HTTP authorization", enforced)
        before = self.metrics()
        for _ in range(3):
            r = self.request("approved", self.address)
            if not classify(r.returncode, r.stdout, "public"):
                raise RuntimeError("approved telemetry request failed")
        deadline = time.monotonic() + 45
        after = before
        while time.monotonic() < deadline:
            after = self.metrics()
            if after - before >= 3:
                break
            time.sleep(2)
        self.report["mutualTlsApprovedCounterDelta"] = after-before
        self.check("destination telemetry proves three new approved mutual TLS requests", after-before >= 3)

    def cleanup(self):
        if self.started:
            self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", self.config,
                     timeout=180)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"status": "failed", "istioVersion": ISTIO_VERSION, "checks": [], "matrices": {}}
    with tempfile.TemporaryDirectory(prefix="mesh-lab-") as directory:
        lab = Lab(directory, report)
        try:
            lab.exercise()
            report["status"] = "passed"
        except Exception as exc:
            report["error"] = str(exc)
            print(report["error"], file=sys.stderr)
        finally:
            try:
                lab.cleanup()
                report["cleanupErrors"] = []
            except Exception as exc:
                report["status"] = "failed"
                report["cleanupErrors"] = [str(exc)]
            (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        return 1
    print("Istio mTLS and identity-based HTTP authorization verified in isolated kind cluster.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
