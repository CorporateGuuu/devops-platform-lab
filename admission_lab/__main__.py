"""Rehearse native CEL admission in a private, disposable kind cluster."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from .policy import OWNER, POLICIES, STAGE, approved_image, bindings, policies, workload

WARN, ENFORCE, CONTROL = "policy-warn", "policy-enforce", "policy-control"

class Lab:
    def __init__(self, tmp, report, ref):
        self.name = "admission-" + uuid.uuid4().hex[:10]
        self.config = str(Path(tmp) / "kubeconfig")
        self.report = report
        self.ref = ref
        replacement = ("0" if ref[-1] != "0" else "1")
        self.bad = ref[:-1] + replacement
        self.created = False

    def run(self, *args, data=None, check=True, timeout=120):
        result = subprocess.run(args, input=json.dumps(data) if data is not None else None,
                                text=True, capture_output=True, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError(f"{args[0]} {args[1]} failed: {result.stderr[-2500:]}")
        return result

    def kube(self, *args, **kwargs):
        return self.run("kubectl", "--kubeconfig", self.config,
                        "--context", "kind-" + self.name, *args, **kwargs)

    def create(self, obj, dry=True, **kwargs):
        return self.kube("create", *(["--dry-run=server"] if dry else []), "-f", "-", "-o", "json",
                         data=obj, **kwargs)

    def record(self, name, result, response):
        self.report["checks"].append({"check": name, "result": result,
                                      "message": response.stderr.strip()[-1500:]})
        print(name + ": " + result, flush=True)

    def expect(self, name, response, result, policy=None, message=None):
        stderr = response.stderr
        if result == "allowed":
            ok = response.returncode == 0 and "platform policy:" not in stderr
        elif result == "warned":
            ok = response.returncode == 0 and "Warning:" in stderr and policy in stderr and message in stderr
        elif result == "denied":
            ok = response.returncode != 0 and policy in stderr and message in stderr
        else:
            raise AssertionError(result)
        if not ok:
            raise RuntimeError(f"{name}: expected {result}, got {response.returncode}: {stderr[-1500:]}")
        self.record(name, result, response)

    def converge(self, stage, ns, kind="Pod"):
        # Binding propagation is asynchronous. Require an actual known denial or warning;
        # an unrelated API error never counts as success.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            response = self.create(workload(kind, ns, self.bad), check=False)
            marker = "platform policy: unapproved container image"
            named = POLICIES[kind] in response.stderr and marker in response.stderr
            if named and ((stage == "warn" and response.returncode == 0 and "Warning:" in response.stderr)
                          or (stage == "enforce" and response.returncode != 0)):
                self.record(f"binding-{kind}-{ns}-{stage}-active", "warned" if stage == "warn" else "denied", response)
                return
            if response.returncode != 0:
                raise RuntimeError("unexpected API response while waiting: " + response.stderr)
            time.sleep(2)
        raise RuntimeError("admission binding never became active: " + stage)

    def setup(self):
        self.created = True
        self.run("kind", "create", "cluster", "--name", self.name, "--kubeconfig",
                 self.config, "--wait", "120s", timeout=300)
        self.kube("get", "--raw=/apis/admissionregistration.k8s.io/v1")
        for ns, stage in ((WARN, "warn"), (ENFORCE, "enforce"), (CONTROL, None)):
            self.kube("create", "namespace", ns)
            if stage:
                self.kube("label", "namespace", ns, STAGE + "=" + stage)
        for obj in [*policies(self.ref), *bindings()]:
            self.create(obj, dry=False)
        self.converge("warn", WARN)
        self.converge("enforce", ENFORCE)
        self.converge("warn", WARN, "Deployment")
        self.converge("enforce", ENFORCE, "Deployment")

    def matrix(self):
        for kind, policy in POLICIES.items():
            for ns, expected in ((WARN, "warned"), (ENFORCE, "denied"), (CONTROL, "allowed")):
                obj = workload(kind, ns, self.bad)
                self.expect(f"{kind}-{ns}-wrong-digest", self.create(obj, check=False),
                            expected, policy, "unapproved container image")
                self.expect(f"{kind}-{ns}-approved", self.create(workload(kind, ns, self.ref), check=False), "allowed")
            def mutate(obj):
                return obj["spec"] if kind == "Pod" else obj["spec"]["template"]["spec"]
            for name, image in (("mutable-tag", self.ref.split("@")[0] + ":candidate"),
                                ("different-registry", self.ref.replace("127.0.0.1", "registry.example.invalid"))):
                self.expect(f"{kind}-{name}", self.create(workload(kind, ENFORCE, image), check=False),
                            "denied", policy, "unapproved container image")
            obj = workload(kind, ENFORCE, self.ref)
            mutate(obj)["initContainers"] = [{"name": "init", "image": self.bad}]
            self.expect(f"{kind}-init", self.create(obj, check=False), "denied", policy, "unapproved init container image")
            obj = workload(kind, ENFORCE, self.ref)
            mutate(obj)["initContainers"] = [{"name": "init", "image": self.ref}]
            self.expect(f"{kind}-approved-init", self.create(obj, check=False), "allowed")
            obj = workload(kind, ENFORCE, self.ref)
            meta = obj["metadata"] if kind == "Pod" else obj["spec"]["template"]["metadata"]
            del meta["labels"][OWNER]
            self.expect(f"{kind}-owner", self.create(obj, check=False), "denied", policy, "missing or unauthorized owner")

    def updates_and_governance(self):
        # Real persisted objects with no scheduling or replicas. All image changes
        # are server-side dry-runs; the registry was intentionally destroyed upstream.
        for kind, policy in POLICIES.items():
            obj = workload(kind, ENFORCE, self.ref, "update-fixture")
            self.create(obj, dry=False)
            resource = kind.lower() + "/update-fixture"
            prefix = "/spec" if kind == "Pod" else "/spec/template/spec"
            for label, image, outcome in (("approved", self.ref, "allowed"), ("different", self.bad, "denied")):
                patch = json.dumps([{"op": "replace", "path": prefix + "/containers/0/image", "value": image}])
                p = self.kube("-n", ENFORCE, "patch", resource, "--type=json", "-p", patch,
                              "--dry-run=server", "-o", "json", check=False)
                self.expect(f"{kind}-update-{label}", p, outcome, policy, "unapproved container image")
        # The ephemeralcontainers subresource needs its own matching rule.
        for label, image, outcome in (("approved", self.ref, "allowed"), ("different", self.bad, "denied")):
            patch = json.dumps({"spec": {"ephemeralContainers": [{"name": "debugger", "image": image}]}})
            p = self.kube("-n", ENFORCE, "patch", "pod/update-fixture", "--subresource=ephemeralcontainers",
                          "--type=merge", "-p", patch, "--dry-run=server", "-o", "json", check=False)
            self.expect("Pod-ephemeral-" + label, p, outcome, POLICIES["Pod"], "unapproved ephemeral container image")
        self.kube("-n", ENFORCE, "create", "serviceaccount", "developer")
        self.kube("-n", ENFORCE, "create", "role", "developer", "--verb=create,get,patch", "--resource=pods,deployments")
        self.kube("-n", ENFORCE, "create", "rolebinding", "developer", "--role=developer",
                  "--serviceaccount=" + ENFORCE + ":developer")
        identity = "--as=system:serviceaccount:" + ENFORCE + ":developer"
        for image, outcome in ((self.ref, "allowed"), (self.bad, "denied")):
            p = self.kube(identity, "create", "--dry-run=server", "-f", "-", "-o", "json",
                          data=workload("Pod", ENFORCE, image, "developer-fixture"), check=False)
            self.expect("developer-workload-" + outcome, p, outcome, POLICIES["Pod"], "unapproved container image")
        for name, args, marker in (
            ("developer-cannot-remove-namespace-label", ["label", "namespace", ENFORCE, STAGE + "-", "--dry-run=server"], "namespaces"),
            ("developer-cannot-change-binding", ["patch", "validatingadmissionpolicybinding", "enforce-" + POLICIES["Pod"],
               "--type=merge", "-p", '{"spec":{"validationActions":["Warn"]}}', "--dry-run=server"], "validatingadmissionpolicybindings"),
        ):
            p = self.kube(identity, *args, check=False)
            if p.returncode == 0 or "forbidden" not in p.stderr.lower() or marker not in p.stderr:
                raise RuntimeError(name + ": unexpected response " + p.stderr)
            self.record(name, "denied-by-rbac", p)
        # Confirm dry-runs did not change the persisted state.
        pod = json.loads(self.kube("-n", ENFORCE, "get", "pod/update-fixture", "-o", "json").stdout)
        dep = json.loads(self.kube("-n", ENFORCE, "get", "deployment/update-fixture", "-o", "json").stdout)
        if (pod["spec"]["containers"][0]["image"] != self.ref or pod["spec"].get("ephemeralContainers")
                or not pod["spec"].get("schedulingGates") or dep["spec"]["replicas"] != 0
                or dep["spec"]["template"]["spec"]["containers"][0]["image"] != self.ref):
            raise RuntimeError("dry-run unexpectedly changed live state")
        self.report["persistedStateUnchanged"] = True

    def cleanup(self):
        if self.created:
            self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", self.config, timeout=180)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supply-report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"status": "failed", "checks": []}
    with tempfile.TemporaryDirectory(prefix="admission-lab-") as tmp:
        lab = None
        try:
            raw = args.supply_report.read_bytes()
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
            ref = approved_image(json.loads(raw), commit)
            report.update({"sourceCommit": commit, "approvedImage": ref,
                           "supplyReportSha256": hashlib.sha256(raw).hexdigest()})
            (args.output / "policies.json").write_text(json.dumps(list(policies(ref)), indent=2) + "\n")
            (args.output / "bindings.json").write_text(json.dumps(list(bindings()), indent=2) + "\n")
            lab = Lab(tmp, report, ref)
            lab.setup()
            lab.matrix()
            lab.updates_and_governance()
            lab.kube("label", "namespace", WARN, STAGE + "=enforce", "--overwrite")
            lab.converge("enforce", WARN)
            lab.converge("enforce", WARN, "Deployment")
            report["warnNamespacePromotedToDeny"] = True
            report["status"] = "passed"
        except Exception as exc:
            report["error"] = str(exc)
            print(str(exc), file=sys.stderr)
        finally:
            try:
                if lab:
                    lab.cleanup()
                report["cleanupErrors"] = []
            except Exception as exc:
                report["cleanupErrors"] = [str(exc)]
                report["status"] = "failed"
            (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        return 1
    print("Native admission policy verified: warn, deny, namespace scope, updates and governance.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
