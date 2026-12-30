"""Live, secret-safe workload identity and rotation exercise in a private kind cluster."""
import argparse
import base64
import json
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

from .model import (NS, OTHER, POD, AUDIENCE, WRONG_AUDIENCE, IMAGE, SECRET,
                    fixtures, secret, pod, bound_claims, valid_review, rejected_review,
                    api_outcome, loopback_endpoint)

class Lab:
    def __init__(self, directory, report):
        self.name = "identity-" + uuid.uuid4().hex[:10]
        self.directory = Path(directory)
        self.config = str(self.directory / "kubeconfig")
        self.report = report
        self.started = False

    def run(self, *args, data=None, timeout=120, sensitive=False):
        result = subprocess.run(args, input=json.dumps(data) if data is not None else None,
                                capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            # Never include token, secret, kubeconfig or API response material in errors.
            raise RuntimeError(f"{args[0]} operation failed" +
                               ("" if sensitive else ": " + result.stderr[-1400:]))
        return result.stdout

    def kube(self, *args, **kwargs):
        return self.run("kubectl", "--kubeconfig", self.config, "--context", "kind-" + self.name,
                        *args, **kwargs)

    def create(self, obj, sensitive=False):
        self.kube("create", "-f", "-", data=obj, sensitive=sensitive)

    def check(self, label, condition):
        if not condition:
            raise RuntimeError("verification failed: " + label)
        self.report["checks"].append(label)
        print(label + ": passed", flush=True)

    def setup(self):
        self.started = True
        self.run("kind", "create", "cluster", "--name", self.name, "--kubeconfig", self.config,
                 "--wait", "120s", timeout=300)
        platform = self.kube("get", "nodes", "-o",
                             "jsonpath={.items[0].status.nodeInfo.operatingSystem}/{.items[0].status.nodeInfo.architecture}")
        if platform not in {"linux/amd64", "linux/arm64"}:
            raise RuntimeError("unsupported kind node platform")
        self.run("docker", "pull", "--platform", platform, IMAGE, timeout=180)
        archive = self.directory / "image.tar"
        self.run("docker", "image", "save", "--platform", platform, "--output", str(archive), IMAGE, timeout=180)
        self.run("kind", "load", "image-archive", "--name", self.name, str(archive), timeout=180)
        archive.unlink()
        config = json.loads(self.kube("config", "view", "--raw", "--minify", "-o", "json", sensitive=True))
        cluster = config["clusters"][0]["cluster"]
        self.endpoint = loopback_endpoint(cluster["server"])
        ca = base64.b64decode(cluster["certificate-authority-data"], validate=True).decode()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                 urllib.request.HTTPSHandler(context=ssl.create_default_context(cadata=ca)))
        for obj in fixtures():
            self.create(obj)

    def ready_pod(self):
        self.create(pod())
        self.kube("-n", NS, "wait", "--for=condition=Ready", "pod/" + POD, "--timeout=120s", timeout=140)
        uid = self.kube("-n", NS, "get", "pod", POD, "-o", "jsonpath={.metadata.uid}")
        if not uid:
            raise RuntimeError("missing pod UID")
        return uid

    def inside(self, *args):
        return self.kube("-n", NS, "exec", POD, "--", *args, sensitive=True).strip()

    def review(self, token, audience):
        payload = {"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview",
                   "spec": {"token": token, "audiences": [audience]}}
        output = self.kube("create", "-f", "-", "-o", "json", data=payload, sensitive=True)
        try:
            obj = json.loads(output)
            if obj.get("apiVersion") != "authentication.k8s.io/v1" or obj.get("kind") != "TokenReview" or not isinstance(obj.get("status"), dict):
                raise ValueError
            return obj["status"]
        except (AttributeError, KeyError, TypeError, ValueError):
            raise RuntimeError("TokenReview missing valid status") from None

    def request(self, token, path):
        req = urllib.request.Request(self.endpoint + path, headers={"Authorization": "Bearer " + token,
                                                                  "Accept": "application/json"})
        try:
            with self.opener.open(req, timeout=12) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())
        except (OSError, ValueError):
            raise RuntimeError("authenticated API request failed") from None

    def expect_api(self, name, token, path, outcome):
        code, obj = self.request(token, path)
        self.check(name, api_outcome(code, obj, outcome))

    def wait(self, description, predicate, timeout):
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            if predicate():
                return round(time.monotonic() - started, 2)
            time.sleep(3)
        raise RuntimeError("timed out: " + description)

    def exercise(self):
        self.setup()
        first, second = secrets.token_hex(20), secrets.token_hex(20)
        self.create(secret(first), sensitive=True)
        uid = self.ready_pod()
        self.check("default automatic token absent",
                   self.inside("sh", "-c", "test ! -e /var/run/secrets/kubernetes.io/serviceaccount/token && echo absent") == "absent")
        api_token = self.inside("cat", "/identity/api")
        app_token = self.inside("cat", "/identity/application")
        api_claim = bound_claims(api_token, uid)
        app_claim = bound_claims(app_token, uid, AUDIENCE)
        self.check("distinct pod-bound audiences", api_token != app_token and AUDIENCE not in api_claim["audiences"])
        self.check("application token requested short lifetime", 0 < app_claim["lifetimeSeconds"] <= 600)
        self.check("application token review", valid_review(self.review(app_token, AUDIENCE), audience=AUDIENCE))
        self.check("wrong audience rejected", rejected_review(self.review(app_token, WRONG_AUDIENCE)))
        base = f"/api/v1/namespaces/{NS}"
        self.expect_api("projected API token reads permitted ConfigMap", api_token, base+"/configmaps/allowed", "allowed")
        self.expect_api("API denies other ConfigMap", api_token, base+"/configmaps/other", "forbidden")
        self.expect_api("API denies Secret read", api_token, base+"/secrets/"+SECRET, "forbidden")
        self.expect_api("API denies Secret list", api_token, base+"/secrets", "forbidden")
        self.expect_api("API denies cross-namespace read", api_token,
                        f"/api/v1/namespaces/{OTHER}/configmaps/allowed", "forbidden")
        self.expect_api("custom audience cannot authenticate to Kubernetes API", app_token,
                        base+"/configmaps/allowed", "unauthorized")
        self.check("initial mounted secret matches", self.inside("cat", "/credential/credential") == first)
        self.check("initial environment secret matches", self.inside("printenv", "LAB_CREDENTIAL") == first)
        version = self.kube("-n", NS, "get", "secret", SECRET, "-o", "jsonpath={.metadata.resourceVersion}", sensitive=True)
        self.kube("replace", "-f", "-", data=secret(second, version), sensitive=True)
        self.report["volumeRefreshSeconds"] = self.wait("secret volume refresh",
            lambda: self.inside("cat", "/credential/credential") == second, 180)
        self.check("mounted credential rotated in place", self.inside("cat", "/credential/credential") == second)
        self.check("environment snapshot remains old", self.inside("printenv", "LAB_CREDENTIAL") == first)
        self.kube("-n", NS, "delete", "pod", POD, "--wait=true", "--timeout=90s")
        self.report["revocationSeconds"] = self.wait("old workload identity revocation",
            lambda: rejected_review(self.review(app_token, AUDIENCE)), 100)
        self.check("deleted Pod application token revoked", rejected_review(self.review(app_token, AUDIENCE)))
        self.wait("old API credential revocation",
                  lambda: api_outcome(*self.request(api_token, base+"/configmaps/allowed"), "unauthorized"), 100)
        self.expect_api("deleted Pod API token revoked", api_token, base+"/configmaps/allowed", "unauthorized")
        # Recreating the same name cannot revive the old bound token.
        new_uid = self.ready_pod()
        new_app = self.inside("cat", "/identity/application")
        new_api = self.inside("cat", "/identity/api")
        bound_claims(new_api, new_uid)
        bound_claims(new_app, new_uid, AUDIENCE)
        self.check("replacement has new Pod UID", new_uid != uid and new_app != app_token)
        self.check("replacement application token authenticates", valid_review(self.review(new_app, AUDIENCE), audience=AUDIENCE))
        self.check("old token remains rejected after same-name recreation", rejected_review(self.review(app_token, AUDIENCE)))
        self.expect_api("replacement API token reads permitted ConfigMap", new_api, base+"/configmaps/allowed", "allowed")
        self.expect_api("old API token remains revoked after same-name recreation", api_token,
                        base+"/configmaps/allowed", "unauthorized")
        self.check("replacement reads new environment credential", self.inside("printenv", "LAB_CREDENTIAL") == second)
        self.check("replacement reads new volume credential", self.inside("cat", "/credential/credential") == second)

    def cleanup(self):
        if self.started:
            self.run("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", self.config, timeout=180)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"status": "failed", "checks": []}
    # Only check labels and timings are retained. Temporary kubeconfig and all
    # synthetic secrets/tokens stay outside the output directory.
    with tempfile.TemporaryDirectory(prefix="workload-identity-") as directory:
        lab = Lab(directory, report)
        try:
            lab.exercise()
            report["status"] = "passed"
        except Exception as exc:
            # Avoid exception details that might contain a credential from a
            # malformed response. Our own explicit verification errors are safe.
            report["error"] = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            print(report["error"], file=sys.stderr)
        finally:
            try:
                lab.cleanup()
                report["cleanupErrors"] = []
            except Exception:
                report["cleanupErrors"] = ["disposable kind cleanup failed"]
                report["status"] = "failed"
            (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        return 1
    print("Workload identity and secret rotation verified in isolated cluster.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
