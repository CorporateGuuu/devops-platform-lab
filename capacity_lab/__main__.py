"""Run an actual HPA/PDB/load exercise in a randomly named disposable kind cluster."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import uuid

from .model import reservation_plan, hpa_snapshot, settled_minimum, scaled, within_bounds

ROOT = Path(__file__).resolve().parents[1]
NS = "capacity-lab"
SERVICE = "capacity-catalog"
METRICS = "https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.8.0/components.yaml"
MIN, MAX, TARGET = 2, 4, 40
CPU, MEMORY, CPU_LIMIT, MEMORY_LIMIT = "100m", "256Mi", "500m", "512Mi"
LOAD_SECONDS = 150


class Lab:
    def __init__(self, temp, report):
        self.temp = Path(temp)
        self.config = self.temp / "kubeconfig"
        self.name = "capacity-" + uuid.uuid4().hex[:12]
        self.context = "kind-" + self.name
        self.tag = self.name.removeprefix("capacity-")
        self.image = "localhost/capacity-catalog:" + self.tag
        self.env = dict(os.environ, KUBECONFIG=str(self.config))
        self.created = False
        self.built = False
        self.report = report
        self.start_time = monotonic()

    def run(self, *args, timeout=300, capture=False, data=None, check=True):
        if not capture:
            print("+", " ".join(map(str, args)), flush=True)
        return subprocess.run(args, cwd=ROOT, env=self.env, timeout=timeout, check=check,
                              input=data, text=True, capture_output=capture)

    def kube(self, *args, namespace=NS, timeout=90, capture=False, data=None, check=True):
        return self.run("kubectl", "--kubeconfig", str(self.config), "--context", self.context,
                        "-n", namespace, *args, timeout=timeout, capture=capture, data=data, check=check)

    def get(self, *args, namespace=NS):
        return json.loads(self.kube("get", *args, "-o", "json", namespace=namespace, capture=True).stdout)

    def apply(self, manifest):
        self.kube("apply", "-f", "-", data=json.dumps(manifest))

    def setup(self):
        self.run("docker", "build", "--build-arg", "MODULE=catalog-service", "-t", self.image, ".")
        self.built = True
        self.created = True
        self.run("kind", "create", "cluster", "--name", self.name, "--kubeconfig", str(self.config), "--wait", "120s")
        self.run("kind", "load", "docker-image", "--name", self.name, self.image)
        self.report["cluster"] = self.name
        self.report["image"] = self.image
        # Pinned release, HTTPS and bounded retries. Only the private kind API is touched.
        manifest = self.temp / "metrics.yaml"
        self.run("curl", "-fsSL", "--retry", "3", "--retry-all-errors", "--max-time", "60",
                 METRICS, "-o", str(manifest), timeout=270)
        self.kube("apply", "-f", str(manifest), namespace="kube-system")
        # The disposable kind kubelets use certificates not trusted by Metrics Server.
        # Never copy this lab-only TLS exception to a shared or production cluster.
        self.kube("patch", "deployment", "metrics-server", "--type=json",
                  "-p", '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]',
                  namespace="kube-system")
        self.kube("rollout", "status", "deployment/metrics-server", "--timeout=150s",
                  namespace="kube-system", timeout=170)
        self.kube("wait", "--for=condition=Available", "apiservice/v1beta1.metrics.k8s.io",
                  "--timeout=120s", namespace="kube-system", timeout=140)
        values = self.temp / "values.json"
        values.write_text(json.dumps({
            "nameOverride": SERVICE,
            "image": {"registry": "localhost", "repository": "capacity-catalog", "tag": self.tag},
            "resources": {"requests": {"cpu": CPU, "memory": MEMORY},
                          "limits": {"cpu": CPU_LIMIT, "memory": MEMORY_LIMIT}},
            "autoscaling": {"enabled": True, "minReplicas": MIN, "maxReplicas": MAX,
                            "targetCPUUtilizationPercentage": TARGET,
                            "behavior": {"scaleDown": {"stabilizationWindowSeconds": 30}}},
            "podDisruptionBudget": {"enabled": True, "minAvailable": MIN},
            "networkPolicy": {"enabled": True}, "service": {"type": "ClusterIP"},
        }))
        self.run("helm", "upgrade", "--install", SERVICE, "deploy/helm/platform-service", "--namespace", NS,
                 "--create-namespace", "--kubeconfig", str(self.config), "--kube-context", self.context,
                 "--values", str(values), "--wait", "--timeout", "180s")
        nodes = self.get("nodes")
        self.report["nodeAllocatable"] = [{"name": n["metadata"]["name"],
             "cpu": n["status"]["allocatable"]["cpu"], "memory": n["status"]["allocatable"]["memory"]}
             for n in nodes["items"]]
        # Sanity-check the actual installed requests/limits and controller policy.
        deploy = self.get("deployment", SERVICE)
        resources = deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
        expected = {"requests": {"cpu": CPU, "memory": MEMORY}, "limits": {"cpu": CPU_LIMIT, "memory": MEMORY_LIMIT}}
        if resources != expected:
            raise RuntimeError("installed resources do not match planned requests and limits")
        self.report["installedResources"] = resources
        hpa = self.get("hpa", SERVICE)["spec"]
        if hpa["minReplicas"] != MIN or hpa["maxReplicas"] != MAX or hpa["behavior"]["scaleDown"]["stabilizationWindowSeconds"] != 30:
            raise RuntimeError("installed HPA policy mismatch")
        if hpa["metrics"][0]["resource"]["target"]["averageUtilization"] != TARGET:
            raise RuntimeError("installed CPU target mismatch")
        self.report["hpaPolicy"] = hpa

    def observe(self, phase):
        s = hpa_snapshot(self.get("hpa", SERVICE), self.get("deployment", SERVICE), self.get("pdb", SERVICE))
        s = {"elapsedSeconds": round(monotonic() - self.start_time, 2), "phase": phase, **s}
        self.report["observations"].append(s)
        print(json.dumps(s), flush=True)
        # Absent initial metrics are allowed to settle, but observed controller bounds must hold.
        # A fresh Deployment defaults to one replica until the HPA reconciles.
        # Do not confuse that startup transient with a violation after baseline.
        if phase != "idle-baseline" and s["metricsActive"] and not within_bounds(s):
            raise RuntimeError("observed HPA or deployment outside configured bounds after baseline")
        if any(type(s.get(k)) is int and s[k] > MAX for k in ("current", "desired", "replicas", "ready")):
            raise RuntimeError("observed replica count above configured maximum")
        return s

    def wait_for(self, phase, condition, duration):
        started = monotonic()
        deadline = started + duration
        while True:
            s = self.observe(phase)
            if condition(s):
                return round(monotonic() - started, 2)
            if monotonic() >= deadline:
                raise RuntimeError(f"{phase} did not reach a verified gate within {duration}s")
            sleep(5)

    def blocked_eviction(self):
        pods = self.get("pods", "-l", "app.kubernetes.io/instance=" + SERVICE)["items"]
        if len(pods) != MIN:
            raise RuntimeError("expected two baseline pods")
        pod = pods[0]["metadata"]["name"]
        uid = pods[0]["metadata"]["uid"]
        payload = {"apiVersion": "policy/v1", "kind": "Eviction",
                   "metadata": {"name": pod, "namespace": NS}}
        # Actual eviction API request, expected to be denied by the real PDB.
        response = self.kube("create", "--raw", f"/api/v1/namespaces/{NS}/pods/{pod}/eviction",
                             "-f", "-", data=json.dumps(payload), capture=True, check=False)
        if response.returncode == 0 or "disruption budget" not in response.stderr.lower():
            raise RuntimeError("eviction did not return the expected PDB refusal: " + response.stderr)
        if self.get("pod", pod)["metadata"]["uid"] != uid:
            raise RuntimeError("baseline pod unexpectedly replaced")
        self.report["pdbEviction"] = {"denied": True, "pod": pod, "reason": response.stderr.strip()}

    def start_load(self, name="capacity-load", workers=16, seconds=LOAD_SECONDS, prepare=True):
        if prepare:
            self.run("javac", "--release", "21", "-d", str(self.temp), str(ROOT / "capacity_lab/CapacityLoad.java"))
            self.kube("create", "configmap", "capacity-driver", "--from-file=" + str(self.temp / "CapacityLoad.class"))
        self.apply({
            "apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name, "namespace": NS},
            "spec": {"backoffLimit": 0, "activeDeadlineSeconds": seconds + 65, "template": {
                "metadata": {"labels": {"app": "capacity-load"}},
                "spec": {"restartPolicy": "Never", "automountServiceAccountToken": False,
                         "securityContext": {"runAsNonRoot": True, "runAsUser": 10001,
                                             "seccompProfile": {"type": "RuntimeDefault"}},
                         "containers": [{"name": "load", "image": self.image, "imagePullPolicy": "IfNotPresent",
                                         "command": ["java", "-cp", "/driver", "CapacityLoad", str(workers), str(seconds)],
                                         "securityContext": {"allowPrivilegeEscalation": False,
                                                             "readOnlyRootFilesystem": True,
                                                             "capabilities": {"drop": ["ALL"]}},
                                         "resources": {"requests": {"cpu": "100m", "memory": "128Mi"},
                                                       "limits": {"cpu": "1", "memory": "512Mi"}},
                                         "volumeMounts": [{"name": "driver", "mountPath": "/driver", "readOnly": True},
                                                          {"name": "tmp", "mountPath": "/tmp"}]}],
                         "volumes": [{"name": "driver", "configMap": {"name": "capacity-driver"}},
                                     {"name": "tmp", "emptyDir": {}}]}}}
        })

    def finish_load(self, name="capacity-load"):
        self.kube("wait", "--for=condition=complete", "job/" + name, "--timeout=220s", timeout=240)
        logs = self.kube("logs", "job/" + name, capture=True).stdout
        print(logs, flush=True)
        summary = json.loads(logs.strip().splitlines()[-1])
        if type(summary.get("successes")) is not int or summary["successes"] < 100 or type(summary.get("errors")) is not int:
            raise RuntimeError("invalid workload evidence")
        if summary["errors"] > max(1, summary["successes"] // 100):
            raise RuntimeError("workload exceeded the lab failure threshold")
        return summary

    def exercise(self):
        self.setup()
        self.report["baselineSeconds"] = self.wait_for("idle-baseline", lambda s: settled_minimum(s, TARGET), 220)
        self.blocked_eviction()
        self.start_load()
        self.report["scaleOutSeconds"] = self.wait_for("under-load", scaled, LOAD_SECONDS + 25)
        self.report["load"] = self.finish_load()
        self.report["scaleInSeconds"] = self.wait_for("after-load", lambda s: settled_minimum(s, TARGET), 240)
        # A short second workload proves actual API access after scale-in.
        self.start_load(name="capacity-recovery-probe", workers=2, seconds=10, prepare=False)
        self.report["recoveryProbe"] = self.finish_load("capacity-recovery-probe")

    def cleanup(self):
        errors = []
        if self.created:
            try:
                self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", str(self.config), timeout=120)
            except (OSError, subprocess.SubprocessError) as exc:
                errors.append(str(exc))
        if self.built:
            try:
                self.run("docker", "image", "rm", self.image, timeout=60)
            except (OSError, subprocess.SubprocessError) as exc:
                errors.append(str(exc))
        return errors


def drill(output):
    output.mkdir(mode=0o700, exist_ok=False)
    report = {"schemaVersion": 1, "passed": False, "metrics": "real Kubernetes Resource Metrics API via Metrics Server v0.8.0",
              "scope": "disposable kind; synthetic HTTP load; no live cloud cost estimate",
              "plan": reservation_plan(MIN, MAX, CPU, MEMORY, CPU_LIMIT, MEMORY_LIMIT), "observations": []}
    with tempfile.TemporaryDirectory(prefix="capacity-lab-") as temp:
        lab = Lab(temp, report)
        try:
            lab.exercise()
            report["passed"] = True
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
            report["error"] = str(exc)
        finally:
            report["cleanupErrors"] = lab.cleanup()
            if report["cleanupErrors"]:
                report["passed"] = False
            (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if not report["passed"]:
        raise RuntimeError(report.get("error") or "cleanup failed")
    print("Capacity verified: real metrics, scale-out, scale-in, bounded replicas, blocked voluntary eviction and HTTP load.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        drill(args.output)
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
