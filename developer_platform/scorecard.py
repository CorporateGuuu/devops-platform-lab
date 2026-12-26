"""Static onboarding scorecard; not proof of runtime or production readiness."""

import argparse
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-service\Z")
TEAM = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
TAG = re.compile(r"[0-9a-f]{8,40}\Z")
NS = {"m": "http://maven.apache.org/POM/4.0.0"}
REGISTRY = "example.invalid/platform-lab"


def validate_identity(service, owner, tag):
    if not isinstance(service, str) or not SLUG.fullmatch(service) or len(service) > 45:
        raise ValueError("service must be a lowercase name ending in -service (max 45 characters)")
    if not isinstance(owner, str) or not TEAM.fullmatch(owner) or len(owner) > 63:
        raise ValueError("owner must be a lowercase team slug")
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise ValueError("tag must be an 8–40 character lowercase hexadecimal revision")


def read(root, relative):
    path = root / relative
    # All expected paths are known or built from validated slugs. Refuse symlinks
    # so an onboarding review cannot accidentally read another checkout.
    if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent and root in (p, *p.parents)):
        raise ValueError(f"symlink not allowed: {relative}")
    if not path.is_file():
        raise ValueError(f"missing file: {relative}")
    return path.read_text(encoding="utf-8")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def properties(content):
    pairs = {}
    for line in content.splitlines():
        if not line or line.startswith("#"):
            continue
        k, sep, v = line.partition("=")
        require(sep and k not in pairs, "malformed or duplicate property")
        pairs[k] = v
    return pairs


def score(directory):
    root = Path(directory).absolute()
    checks = []

    def check(name, fn):
        try:
            fn()
            checks.append({"check": name, "passed": True})
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ET.ParseError) as exc:
            checks.append({"check": name, "passed": False, "detail": str(exc)})

    identity = {}

    def catalog():
        obj = json.loads(read(root, "service.json"))
        require(isinstance(obj, dict) and obj.get("schemaVersion") == 1, "invalid service catalog schema")
        validate_identity(obj["service"], obj["owner"], obj["revision"])
        require(obj.get("lifecycle") == "practice" and obj.get("dataClassification") == "synthetic-only",
                "service must declare practice lifecycle and synthetic-only data")
        identity.update(obj)

    check("service catalog and ownership", catalog)
    if not identity:
        return {"passed": 0, "total": 9, "ready_for_ci": False, "checks": checks + [
            {"check": label, "passed": False, "detail": "service identity not validated"} for label in (
                "shared Maven build", "sample API and tests", "application telemetry", "environment profiles",
                "container baseline", "Helm and policy baseline", "verification workflow", "operator documentation")
        ]}

    service, owner, tag = (identity[k] for k in ("service", "owner", "revision"))
    package = service.replace("-", "_")
    java = f"{service}/src/main/java/com/platformlab/{package}"
    tests = f"{service}/src/test/java/com/platformlab/{package}"

    def build():
        parent = ET.fromstring(read(root, "pom.xml"))
        module = ET.fromstring(read(root, service + "/pom.xml"))
        require([n.text for n in parent.findall("m:modules/m:module", NS)] == [service], "unexpected module list")
        require(parent.findtext("m:properties/m:java.version", namespaces=NS) == "21", "Java 21 required")
        require(module.findtext("m:parent/m:artifactId", namespaces=NS) ==
                parent.findtext("m:artifactId", namespaces=NS), "module parent mismatch")
        require(module.findtext("m:artifactId", namespaces=NS) == service
                and module.findtext("m:build/m:finalName", namespaces=NS) == service, "artifact identity mismatch")
        deps = {n.text for n in module.findall("m:dependencies/m:dependency/m:artifactId", NS)}
        require({"spring-boot-starter-web", "spring-boot-starter-actuator", "micrometer-registry-prometheus",
                 "micrometer-tracing-bridge-otel", "spring-boot-starter-test"} <= deps, "required dependencies missing")
        require("dependencyConvergence" in read(root, "pom.xml"), "shared enforcer rule missing")

    def api():
        source = read(root, java + "/ServiceApplication.java")
        test = read(root, tests + "/ServiceApplicationTest.java")
        require("@SpringBootApplication" in source and '@GetMapping("/api/status")' in source,
                "sample API missing")
        require(all(x in test for x in ('"/api/status"', '"/actuator/health/readiness"',
                                      '"/actuator/health/liveness"', '"/actuator/prometheus"', "@Test")),
                "required API/probe/metrics regression tests missing")

    def telemetry():
        cfg = properties(read(root, service + "/src/main/resources/application.properties"))
        require(cfg["spring.application.name"] == service and cfg["server.port"] == "8080", "service name/port mismatch")
        require(cfg["management.endpoint.health.probes.enabled"] == "true", "health probes disabled")
        require(set(cfg["management.endpoints.web.exposure.include"].split(",")) == {"health", "info", "prometheus"},
                "unexpected actuator exposure")
        require(cfg["management.metrics.distribution.percentiles-histogram.http.server.requests"] == "true",
                "request histogram missing")

    def profiles():
        for env in ("dev", "prod"):
            v = json.loads(read(root, f"profiles/{env}.json"))
            require(v["image"] == {"registry": REGISTRY, "repository": service, "tag": tag}, "candidate image mismatch")
            require(v["networkPolicy"]["enabled"] is True and v["service"]["type"] == "ClusterIP"
                    and v["service"]["targetPort"] == 8080, "unsafe network/service setting")
            require(v["metrics"]["serviceMonitor"]["enabled"] is True and v["metrics"]["prometheusRule"]["enabled"] is True
                    and v["metrics"]["dashboard"]["enabled"] is True, "monitoring disabled")
            require(v["metrics"]["slo"]["enabled"] is True
                    and v["metrics"]["slo"]["availabilityObjective"] == 0.999, "SLO baseline changed")
            if env == "dev":
                require(v["replicaCount"] == 1 and v["autoscaling"]["enabled"] is False, "dev scaling mismatch")
            else:
                require(v["autoscaling"]["enabled"] is True
                        and 2 <= v["autoscaling"]["minReplicas"] <= v["autoscaling"]["maxReplicas"]
                        and v["podDisruptionBudget"]["enabled"] is True, "prod candidate scaling mismatch")

    def container():
        d = read(root, "Dockerfile")
        require(all(x in d for x in ("USER 10001", "eclipse-temurin:21-jre-alpine", "ARG MODULE",
                                     "COPY ${MODULE}/target/${MODULE}.jar", "JarLauncher")),
                "shared Dockerfile baseline missing")

    def policy():
        chart = "deploy/helm/platform-service"
        dep = read(root, chart + "/templates/deployment.yaml")
        require(all(x in dep for x in ("runAsNonRoot: true", "readOnlyRootFilesystem: true",
                                      "allowPrivilegeEscalation: false", "drop: [\"ALL\"]", "startupProbe:",
                                      "readinessProbe:", "livenessProbe:")), "shared deployment baseline missing")
        require("PlatformServiceSLOFastBurn" in read(root, chart + "/templates/slo-rule.yaml"), "SLO template missing")
        require("deny contains" in read(root, "security/deployment.rego"), "OPA policy missing")

    def workflow():
        flow = read(root, ".github/workflows/ci.yml")
        verify = read(root, "scripts/verify-service.sh")
        require("contents: read" in flow and "scripts/verify-service.sh" in flow and "pull_request:" in flow,
                "golden-path CI workflow missing")
        require(all(x in verify for x in ("mvn -B -ntp verify", "helm lint", "opa eval", "docker build",
                                         "docker run", "tools/scorecard.py", "/api/status", "/actuator/prometheus")),
                "verification checks missing")

    def docs():
        for file in ("README.md", "RUNBOOK.md"):
            doc = read(root, file)
            require(service in doc and owner in doc and "practice" in doc.lower(), "owner/scope documentation missing")
        require("No production deployment" in read(root, "RUNBOOK.md"), "operational boundary missing")

    for name, test in (("shared Maven build", build), ("sample API and tests", api),
                       ("application telemetry", telemetry), ("environment profiles", profiles),
                       ("container baseline", container), ("Helm and policy baseline", policy),
                       ("verification workflow", workflow), ("operator documentation", docs)):
        check(name, test)
    passed = sum(c["passed"] for c in checks)
    return {"service": service, "passed": passed, "total": len(checks), "ready_for_ci": passed == len(checks),
            "checks": checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    result = score(args.directory)
    print(json.dumps(result, indent=2))
    return 0 if result["ready_for_ci"] else 1


if __name__ == "__main__":
    sys.exit(main())
