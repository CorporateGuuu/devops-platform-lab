"""Exercise live canary and blue-green traffic in a fresh kind cluster."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import uuid

from sre_lab.__main__ import read_signal
from .fixture import prometheus_fixture, SERVICE, NAMESPACE
from .rollout import Router, Rollout, gateway, fetch, valid_products

ROOT = Path(__file__).resolve().parents[1]


def command(args, env, timeout=300):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(args, cwd=ROOT, env=env, timeout=timeout, check=True)


class Cluster:
    def __init__(self, temp):
        ident = uuid.uuid4().hex[:12]
        self.name = "progressive-" + ident
        self.image = "localhost/progressive-catalog:" + ident
        self.tag = ident
        self.env = dict(os.environ, KUBECONFIG=str(Path(temp) / "kubeconfig"))
        self.config = self.env["KUBECONFIG"]
        self.temp = Path(temp)
        self.forwards = {}
        self.created = False
        self.built = False

    def run(self, *args, timeout=300):
        command(list(args), self.env, timeout)

    def kubectl(self, *args):
        self.run("kubectl", "--kubeconfig", self.config, "--context", "kind-" + self.name, "-n", NAMESPACE, *args)

    def start(self):
        self.run("docker", "build", "--build-arg", "MODULE=catalog-service", "-t", self.image, ".")
        self.built = True
        self.created = True
        self.run("kind", "create", "cluster", "--name", self.name, "--kubeconfig", self.config, "--wait", "120s")
        self.run("kind", "load", "docker-image", "--name", self.name, self.image)
        for slot in ("blue", "green"):
            values = self.temp / (slot + ".json")
            values.write_text(json.dumps({
                "nameOverride": slot, "image": {"registry": "localhost", "repository": "progressive-catalog", "tag": self.tag},
                "replicaCount": 1, "autoscaling": {"enabled": False}, "podDisruptionBudget": {"enabled": False},
                "networkPolicy": {"enabled": True}, "service": {"type": "ClusterIP"},
            }))
            self.run("helm", "upgrade", "--install", slot, "deploy/helm/platform-service",
                     "--namespace", NAMESPACE, "--create-namespace", "--kubeconfig", self.config,
                     "--kube-context", "kind-" + self.name, "--values", str(values), "--wait", "--timeout", "180s")
        return self.forward("blue"), self.forward("green")

    def forward(self, slot):
        path = self.temp / (slot + "-forward.log")
        with path.open("w") as log:
            process = subprocess.Popen(["kubectl", "--kubeconfig", self.config, "--context", "kind-" + self.name,
                                        "-n", NAMESPACE, "port-forward", "--address", "127.0.0.1",
                                        "service/" + slot, ":80"], cwd=ROOT, env=self.env,
                                       stdout=log, stderr=subprocess.STDOUT)
        self.forwards[slot] = process
        deadline = monotonic() + 30
        while monotonic() < deadline:
            output = path.read_text()
            match = re.search(r"Forwarding from 127\.0\.0\.1:([0-9]+) ->", output)
            if process.poll() is not None:
                raise RuntimeError("port-forward exited: " + output)
            if match:
                port = int(match[1])
                status, body, _ = fetch(port)
                if status == 200 and valid_products(body):
                    return port
            sleep(.25)
        raise RuntimeError("port-forward did not become ready: " + path.read_text())

    def close_forward(self, slot):
        process = self.forwards.pop(slot, None)
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def lose_candidate(self):
        self.kubectl("scale", "deployment/green", "--replicas=0")
        self.kubectl("rollout", "status", "deployment/green", "--timeout=90s")
        self.close_forward("green")

    def restore_candidate(self):
        self.kubectl("scale", "deployment/green", "--replicas=1")
        self.kubectl("rollout", "status", "deployment/green", "--timeout=120s")
        return self.forward("green")

    def cleanup(self):
        failures = []
        for slot in tuple(self.forwards):
            try:
                self.close_forward(slot)
            except (OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
        if self.created:
            try:
                self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", self.config, timeout=120)
            except (OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
        if self.built:
            try:
                self.run("docker", "image", "rm", self.image, timeout=60)
            except (OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
        return failures


def verify_scenario(name, result, expected, reason=None):
    wanted = 100 if expected == "promoted" else 0
    if result["outcome"] != expected or result["final_green_percent"] != wanted:
        raise RuntimeError(f"{name}: expected {expected} at {wanted}% green")
    if reason is not None and result["reason"] != reason:
        raise RuntimeError(f"{name}: unexpected reason {result['reason']}")


def drill(output):
    # Never overwrite evidence belonging to another run.
    output.mkdir(mode=0o700, exist_ok=False)
    report = {"schemaVersion": 1, "sreEvidence": "synthetic instant-vector fixture",
              "backend": "two Helm releases of the same catalog image in disposable kind",
              "scenarios": [], "passed": False}
    error = None
    with tempfile.TemporaryDirectory(prefix="progressive-lab-") as temp:
        cluster = Cluster(temp)
        report["cluster"] = cluster.name
        report["image"] = cluster.image
        try:
            blue, green = cluster.start()
            modes = [("healthy-canary", "canary", 1, False, "promoted", None),
                     ("healthy-blue-green", "blue-green", 1, False, "promoted", None),
                     ("budget-hold", "canary", 0, False, "rolled-back", "SRE hold"),
                     ("missing-telemetry", "canary", None, False, "rolled-back", "SRE unknown"),
                     ("failed-canary", "canary", 1, True, "rolled-back", "failed traffic window"),
                     ("failed-blue-green", "blue-green", 1, True, "rolled-back", "failed traffic window")]
            for name, strategy, signal, fault, expected, reason in modes:
                router = Router(blue, green)
                with gateway(router) as port, prometheus_fixture(lambda: signal) as monitor:
                    runner = Rollout(router, port, lambda: read_signal(f"http://127.0.0.1:{monitor}", SERVICE, NAMESPACE))
                    result = runner.run(strategy, cluster.lose_candidate if fault else None)
                    report["scenarios"].append({"name": name, "strategy": strategy, "expectedOutcome": expected, **result})
                    verify_scenario(name, result, expected, reason)
                    print(name, result["outcome"], result["final_green_percent"], flush=True)
                if fault:
                    green = cluster.restore_candidate()
            report["passed"] = True
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            error = str(exc)
            report["error"] = error
        finally:
            report["cleanupErrors"] = cluster.cleanup()
            if report["cleanupErrors"]:
                report["passed"] = False
            (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if not report["passed"]:
        raise RuntimeError(error or "cleanup failed; see report")
    print("Progressive delivery verified: six scenarios, both strategies, measured failures and stable restoration.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        drill(args.output)
        return 0
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
