"""Generate a self-contained, verification-only service kit from the lab baseline."""

import argparse
import json
from pathlib import Path
import re
import shutil
import sys

from .scorecard import REGISTRY, score, validate_identity

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = Path(__file__).parent / "templates"


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(root, relative, value):
    write(root, relative, json.dumps(value, indent=2) + "\n")


def scaffold(service, owner, tag, destination):
    validate_identity(service, owner, tag)
    output = Path(destination).absolute()
    # Exclusive target creation: never modify or replace an existing kit.
    output.mkdir(mode=0o700, exist_ok=False)
    try:
        parent = (ROOT / "pom.xml").read_text(encoding="utf-8")
        parent, replaced = re.subn(r"<modules>.*?</modules>",
                                  f"<modules>\n    <module>{service}</module>\n  </modules>",
                                  parent, count=1, flags=re.S)
        if replaced != 1:
            raise ValueError("shared parent does not define a reactor")
        write(output, "pom.xml", parent)
        module = (ROOT / "catalog-service/pom.xml").read_text(encoding="utf-8")
        module = module.replace("catalog-service", service).replace("Catalog Service", service)
        module = re.sub(r"<description>.*?</description>", "<description>Synthetic practice service.</description>",
                        module, count=1, flags=re.S)
        write(output, f"{service}/pom.xml", module)
        package = service.replace("-", "_")
        for scope, file in (("main", "ServiceApplication.java"), ("test", "ServiceApplicationTest.java")):
            template = (TEMPLATES / (file + ".txt")).read_text(encoding="utf-8")
            write(output, f"{service}/src/{scope}/java/com/platformlab/{package}/{file}",
                  template.replace("@PACKAGE@", package).replace("@SERVICE@", service))
        config = (
            f"spring.application.name={service}\n"
            "server.port=8080\n"
            "server.shutdown=graceful\n"
            "spring.lifecycle.timeout-per-shutdown-phase=20s\n"
            "management.endpoints.web.exposure.include=health,info,prometheus\n"
            "management.endpoint.health.probes.enabled=true\n"
            "management.metrics.tags.application=${spring.application.name}\n"
            "management.metrics.distribution.percentiles-histogram.http.server.requests=true\n"
            "management.tracing.sampling.probability=${TRACING_SAMPLING_PROBABILITY:0.1}\n"
        )
        write(output, f"{service}/src/main/resources/application.properties", config)
        write_json(output, "service.json", {"schemaVersion": 1, "service": service, "owner": owner,
                    "revision": tag, "lifecycle": "practice", "dataClassification": "synthetic-only"})
        for env in ("dev", "prod"):
            prod = env == "prod"
            write_json(output, f"profiles/{env}.json", {
                "image": {"registry": REGISTRY, "repository": service, "tag": tag},
                "replicaCount": 2 if prod else 1,
                "service": {"type": "ClusterIP", "targetPort": 8080},
                "networkPolicy": {"enabled": True},
                "autoscaling": {"enabled": prod, "minReplicas": 2, "maxReplicas": 6},
                "podDisruptionBudget": {"enabled": prod, "minAvailable": 1},
                "metrics": {"serviceMonitor": {"enabled": True, "labels": {"release": "kube-prometheus-stack"}},
                            "prometheusRule": {"enabled": True, "labels": {"release": "kube-prometheus-stack"}},
                            "dashboard": {"enabled": True},
                            "slo": {"enabled": True, "availabilityObjective": 0.999}},
                "tracing": {"samplingProbability": "0.1" if prod else "1.0"}
            })
        shutil.copyfile(ROOT / "Dockerfile", output / "Dockerfile")
        shutil.copytree(ROOT / "deploy/helm/platform-service", output / "deploy/helm/platform-service")
        write(output, "security/deployment.rego", (ROOT / "security/deployment.rego").read_text(encoding="utf-8"))
        write(output, "tools/scorecard.py", (Path(__file__).parent / "scorecard.py").read_text(encoding="utf-8"))
        write(output, ".github/workflows/ci.yml", (TEMPLATES / "github-workflow.yml").read_text(encoding="utf-8"))
        write(output, "scripts/verify-service.sh", (TEMPLATES / "verify-service.sh").read_text(encoding="utf-8"))
        (output / "scripts/verify-service.sh").chmod(0o755)
        write(output, ".gitignore", "target/\n__pycache__/\nmetrics.txt\n")
        write(output, "README.md", f"""# {service}

Owner: `{owner}`. Synthetic-only practice kit, generated from the DevOps Platform Lab.
The catalog record in `service.json` is local metadata, not a portal registration.

## Verify locally
Requires Python 3.12, JDK 21, Maven 3.9+, Helm 3, OPA 1.4.2, Docker and curl.
Use a disposable development machine with access to build dependencies.

```bash
python tools/scorecard.py .
mvn -B -ntp verify
bash scripts/verify-service.sh
```

The CI workflow repeats the full verification on push to main and on PRs.
It builds and tests only; no image push or Kubernetes writes occur.
The sample API is GET /api/status on port 8080.
See [RUNBOOK.md](RUNBOOK.md) for ownership, failure signals and limits.
""")
        write(output, "RUNBOOK.md", f"""# {service} runbook

Owner: `{owner}`; lifecycle: practice, synthetic data only.

- API: /api/status; health: /actuator/health/readiness and /actuator/health/liveness.
- Metrics: /actuator/prometheus. The shared Helm chart renders monitoring and
  request-availability SLO rules when monitoring CRDs are available.
- If readiness is down, inspect process logs, configuration and dependencies;
  never route traffic to an unready instance. For a failing scorecard, review
  the reported category rather than removing its gate.
- A changed image, failing Maven test, Helm render, OPA denial or live probe
  failure requires review before promotion. A score of 9/9 is only static
  onboarding evidence. It is not a production reliability measurement.
- No production deployment: profiles reference example.invalid, an intentionally
  non-routable placeholder registry. Before any real rollout, review identity,
  registry/digest, authentication, secrets, monitoring CRDs, network access,
  SLOs, release and rollback procedures with the actual service owner.
- For this disposable local test, the verification script removes its own
  container and its uniquely tagged image on exit; it leaves build outputs and metrics.
""")
        result = score(output)
        if not result["ready_for_ci"]:
            raise ValueError("generated baseline failed scorecard: " + json.dumps(result["checks"]))
        return result
    except BaseException:
        shutil.rmtree(output)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("scaffold", help="create a new isolated service kit")
    gen.add_argument("--service", required=True)
    gen.add_argument("--owner", required=True)
    gen.add_argument("--tag", required=True)
    gen.add_argument("--output", required=True, type=Path)
    review = commands.add_parser("score", help="check a kit's static onboarding baseline")
    review.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        result = (scaffold(args.service, args.owner, args.tag, args.output)
                  if args.command == "scaffold" else score(args.directory))
        print(json.dumps(result, indent=2))
        return 0 if result["ready_for_ci"] else 1
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
