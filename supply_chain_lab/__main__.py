"""Build and verify an OCI image in a randomly named loopback-only registry."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import Request, build_opener, ProxyHandler
import uuid

from . import model as m

ROOT = Path(__file__).resolve().parents[1]
JAR = ROOT / "catalog-service/target/catalog-service.jar"
BASE_TAG = "eclipse-temurin:21-jre-alpine"
REGISTRY = "registry:2.8.3"
ACCEPT = ", ".join(("application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.v2+json",
                    "application/vnd.oci.image.index.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json"))
HTTP = build_opener(ProxyHandler({}))


class Lab:
    def __init__(self, work, output, report):
        self.work = Path(work)
        self.output = output
        self.report = report
        self.uid = uuid.uuid4().hex
        self.registry = "supply-registry-" + self.uid[:12]
        self.app = "supply-app-" + self.uid[:12]
        self.started_registry = False
        self.started_app = False
        self.local_image = "localhost/supply-catalog:" + self.uid[:12]
        self.images = set()
        # No registry auth, no keyless/OIDC or transparency upload. Secrets stay in
        # the private temp directory and subprocess environment, never the artifact.
        self.env = dict(os.environ, COSIGN_PASSWORD=secrets.token_hex(32),
                        SYFT_CHECK_FOR_APP_UPDATE="false")

    def run(self, *args, capture=False, check=True, timeout=180):
        if not capture:
            print("+", " ".join(map(str, args)), flush=True)
        try:
            return subprocess.run(args, cwd=ROOT, env=self.env, check=check, capture_output=capture,
                                  text=True, timeout=timeout)
        except subprocess.CalledProcessError as exc:
            # Preserve actionable diagnostics without exposing environment values.
            detail = (exc.stderr or "")[-2000:]
            raise RuntimeError(f"{args[0]} {args[1]} exited {exc.returncode}: {detail}") from exc

    def wait_http(self, url, timeout=90):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            try:
                with HTTP.open(url, timeout=3) as r:
                    if r.status == 200:
                        return r.read()
            except (URLError, TimeoutError, OSError):
                pass
            sleep(2)
        raise RuntimeError("HTTP readiness gate timed out: " + url)

    def port(self, name, port):
        actual = self.run("docker", "port", name, str(port) + "/tcp", capture=True).stdout.strip()
        match = re.fullmatch(r"127\.0\.0\.1:(\d{1,5})", actual)
        m.require(match is not None and 0 < int(match.group(1)) < 65536, "expected loopback-only published port")
        return actual

    def manifest_digest(self, name_or_digest):
        m.require(re.fullmatch(r"[a-z0-9-]+|sha256:[a-f0-9]{64}", name_or_digest) is not None,
                  "unexpected registry manifest reference")
        req = Request("http://" + self.address + "/v2/platform/catalog/manifests/" + name_or_digest,
                      headers={"Accept": ACCEPT})
        with HTTP.open(req, timeout=10) as response:
            data = response.read()
            digest = response.headers.get("Docker-Content-Digest")
        m.require(m.full_digest(digest) == m.sha256_bytes(data), "registry digest and manifest bytes differ")
        if name_or_digest.startswith("sha256:"):
            m.require(digest == name_or_digest, "registry returned unexpected immutable digest")
        return digest

    def signing(self, action, ref, key, *extra, check=True):
        m.split_ref(ref)
        args = ["cosign", action, "--key", str(key), "--allow-http-registry"]
        if action in ("sign", "attest"):
            args += ["--yes", "--tlog-upload=false"]
        else:
            args += ["--insecure-ignore-tlog"]
        return self.run(*args, *extra, ref, capture=True, check=check, timeout=120)

    def verified(self, ref, key):
        signed = self.signing("verify", ref, key)
        name, digest = m.split_ref(ref)
        # Cosign validates the signature and digest claims. Independently check
        # emitted critical digest so empty or malformed output cannot authorize.
        records = json.loads(signed.stdout)
        m.require(isinstance(records, list) and len(records) == 1 and
                  records[0]["critical"]["image"]["docker-manifest-digest"] == "sha256:" + digest,
                  "missing or ambiguous verified image signature")
        return m.decode_verified_envelope(self.signing(
            "verify-attestation", ref, key, "--type", "slsaprovenance1").stdout)

    def reject_signature(self, ref, key, label):
        response = self.signing("verify", ref, key, check=False)
        # A negative test must be a signature-specific refusal, not a timeout or
        # generic transport failure. The original digest is reverified afterward.
        msg = (response.stderr + response.stdout).lower()
        markers = ("no signatures found", "no matching signatures", "no valid signatures",
                   "signature verification failed", "invalid signature", "verification failed")
        m.require(response.returncode != 0 and any(marker in msg for marker in markers)
                  and not any(word in msg for word in ("connection refused", "i/o timeout", "context deadline exceeded")),
                  "expected specific signature refusal for " + label + ": " + msg[-800:])
        self.report["negativeChecks"].append({"check": label, "result": "denied"})

    def reject_policy(self, statement, expected, label, reason):
        try:
            m.verify_statement(statement, expected)
        except m.GateError as exc:
            m.require(reason in str(exc), "unexpected release denial reason")
            self.report["negativeChecks"].append({"check": label, "result": "denied", "reason": str(exc)})
            return
        raise RuntimeError("release gate accepted " + label)

    def setup(self):
        m.require(JAR.is_file(), "build the catalog JAR with Maven first")
        self.run("git", "diff", "--quiet", "HEAD", "--", ".")
        commit = self.run("git", "rev-parse", "HEAD", capture=True).stdout.strip()
        m.require(m.GIT.fullmatch(commit) is not None, "could not identify checkout commit")
        jar_hash = m.sha256_bytes(JAR.read_bytes())
        self.run("docker", "pull", BASE_TAG, timeout=240)
        digests = json.loads(self.run("docker", "image", "inspect", BASE_TAG,
                                      "--format", "{{json .RepoDigests}}", capture=True).stdout)
        resolved = [x.rsplit("@", 1)[-1] for x in digests
                    if isinstance(x, str) and x.split("@", 1)[0].endswith("eclipse-temurin")]
        m.require(len(set(resolved)) == 1, "could not resolve unique JRE base digest")
        base = resolved[0]
        m.full_digest(base)
        self.images.add(self.local_image)
        self.run("docker", "build", "--build-arg", "MODULE=catalog-service", "--build-arg",
                 "JRE_IMAGE=eclipse-temurin@" + base, "-t", self.local_image, ".", timeout=300)
        m.require(m.sha256_bytes(JAR.read_bytes()) == jar_hash, "JAR changed during build")
        self.started_registry = True
        self.run("docker", "run", "-d", "--rm", "--name", self.registry,
                 "-p", "127.0.0.1::5000", REGISTRY, timeout=240)
        self.address = self.port(self.registry, 5000)
        self.wait_http("http://" + self.address + "/v2/")
        self.repo = self.address + "/platform/catalog"
        self.tag = self.repo + ":candidate"
        self.images.add(self.tag)
        self.run("docker", "tag", self.local_image, self.tag)
        self.run("docker", "push", self.tag, timeout=240)
        digest = self.manifest_digest("candidate")
        self.ref = self.repo + "@" + digest
        self.manifest_digest(digest)
        self.run("docker", "pull", self.ref, timeout=180)
        self.images.add(self.ref)
        self.sbom_path = self.output / "sbom.cdx.json"
        self.run("syft", "scan", "docker:" + self.ref, "-o", "cyclonedx-json=" + str(self.sbom_path), timeout=240)
        self.sbom = self.sbom_path.read_bytes()
        self.expected = m.checked_expected(self.ref, commit, jar_hash, base, self.sbom, self.uid)
        self.report["expected"] = self.expected
        self.report["imageRef"] = self.ref
        self.report["registry"] = self.registry
        self.predicate = self.output / "provenance-predicate.json"
        self.predicate.write_text(json.dumps(m.predicate(self.expected), indent=2) + "\n")

    def exercise(self):
        self.setup()
        good = self.work / "trusted"
        wrong = self.work / "untrusted"
        self.run("cosign", "generate-key-pair", "--output-key-prefix", str(good), capture=True)
        self.run("cosign", "generate-key-pair", "--output-key-prefix", str(wrong), capture=True)
        good_key, good_pub = good.with_suffix(".key"), good.with_suffix(".pub")
        wrong_pub = wrong.with_suffix(".pub")
        (self.output / "lab-signer.pub").write_bytes(good_pub.read_bytes())
        self.signing("sign", self.ref, good_key)
        self.signing("attest", self.ref, good_key, "--type", "slsaprovenance1", "--predicate", str(self.predicate))
        statement = self.verified(self.ref, good_pub)
        m.verify_statement(statement, self.expected)
        (self.output / "verified-statement.json").write_text(json.dumps(statement, indent=2) + "\n")
        self.report["positiveSignatureAndProvenance"] = True

        self.reject_signature(self.ref, wrong_pub, "untrusted-signing-key")
        self.reject_policy(statement, {**self.expected, "commit": "0" * 40}, "wrong-source-commit", "source")
        self.reject_policy(statement, {**self.expected, "sbom": m.sha256_bytes(self.sbom + b" ")},
                           "modified-sbom", "SBOM")
        try:
            m.split_ref(self.tag)
        except m.GateError:
            self.report["negativeChecks"].append({"check": "mutable-tag", "result": "denied"})
        else:
            raise RuntimeError("mutable tag allowed")

        # Replace the *lab registry's* candidate tag with a different, unsigned
        # image. The original immutable digest must remain verifiable.
        self.run("docker", "tag", BASE_TAG, self.tag)
        self.run("docker", "push", self.tag, timeout=240)
        changed = self.manifest_digest("candidate")
        m.require(changed != self.ref.rsplit("@", 1)[-1],
                  "candidate tag did not change to a different digest")
        self.reject_signature(self.repo + "@" + changed, good_pub, "unsigned-tag-substitution")
        self.manifest_digest(self.ref.rsplit("@", 1)[-1])
        original = self.verified(self.ref, good_pub)
        m.verify_statement(original, self.expected)
        self.report["digestSurvivesTagSubstitution"] = True

        # A real Helm render must consume only the exact approved digest. Not
        # cluster admission: this is a pre-deployment render and container smoke.
        values = self.work / "verified-values.json"
        values.write_text(json.dumps({"image": {"registry": self.address, "repository": "platform/catalog",
                                              "digest": self.ref.rsplit("@", 1)[-1]}}))
        rendered = self.run("helm", "template", "release", "deploy/helm/platform-service", "-f", str(values),
                            "--show-only", "templates/deployment.yaml", capture=True).stdout
        images = re.findall(r'^\s+image:\s*"([^"]+)"\s*$', rendered, re.MULTILINE)
        m.require(images == [self.ref], "rendered deployment did not use verified digest")
        self.report["renderedImage"] = images[0]
        bad_values = self.work / "bad-values.json"
        bad_values.write_text(json.dumps({"image": {"digest": "sha256:bad"}}))
        bad = self.run("helm", "template", "release", "deploy/helm/platform-service", "-f", str(bad_values),
                       capture=True, check=False)
        m.require(bad.returncode != 0 and "image.digest" in bad.stderr, "malformed digest rendered")
        self.report["negativeChecks"].append({"check": "invalid-helm-digest", "result": "denied"})

        self.started_app = True
        self.run("docker", "run", "-d", "--rm", "--name", self.app, "--read-only", "--tmpfs", "/tmp",
                 "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "768m",
                 "-p", "127.0.0.1::8080", self.ref, timeout=180)
        payload = json.loads(self.wait_http("http://" + self.port(self.app, 8080) + "/actuator/health/readiness"))
        m.require(payload.get("status") == "UP", "verified container is not ready")
        actual = self.run("docker", "inspect", self.app, "--format", "{{.Config.Image}}", capture=True).stdout.strip()
        m.require(actual == self.ref, "running container does not reference approved digest")
        self.report["verifiedContainerReady"] = True

    def cleanup(self):
        errors = []
        for name, started in ((self.app, self.started_app), (self.registry, self.started_registry)):
            if started:
                try:
                    result = self.run("docker", "rm", "-f", name, capture=True, check=False)
                    if result.returncode != 0 and "no such container" not in result.stderr.lower():
                        errors.append(result.stderr.strip())
                except Exception as exc:
                    errors.append(str(exc))
        # Remove only our randomly named/tagged artifacts; shared base/registry
        # image cache is not deleted.
        for image in self.images:
            try:
                result = self.run("docker", "image", "rm", image, capture=True, check=False)
                if result.returncode != 0 and "no such image" not in result.stderr.lower():
                    errors.append(result.stderr.strip())
            except Exception as exc:
                errors.append(str(exc))
        self.report["cleanupErrors"] = errors
        return not errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "failed", "negativeChecks": []}
    with tempfile.TemporaryDirectory(prefix="supply-chain-lab-") as work:
        lab = Lab(work, output, report)
        try:
            lab.exercise()
            report["status"] = "passed"
        except Exception as exc:
            report["error"] = str(exc)
            print(str(exc), file=sys.stderr)
        finally:
            if not lab.cleanup():
                report["status"] = "failed"
            (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        return 1
    print("Supply chain verified: signed OCI image, SLSA provenance, SBOM binding, digest-pinned render and live readiness.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
