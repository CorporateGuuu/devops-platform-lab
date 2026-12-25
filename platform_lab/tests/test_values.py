from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy/helm/platform-service"


def generate(service, env, *options):
    return subprocess.run([sys.executable, "-m", "platform_lab", "values", "--service", service,
                           "--env", env, *options], capture_output=True, text=True)


@pytest.mark.parametrize("env", ["dev", "prod"])
@pytest.mark.parametrize("service", ["catalog-service", "orchestrator-service"])
def test_generated_profile_preserves_settings_and_renders_with_helm(service, env, tmp_path):
    source = ROOT / "deploy/environments" / env / f"{service}.yaml"
    before = source.read_bytes()
    expected = yaml.safe_load(before)
    registry = "mirror.example.org:5000/lab"
    tag = "1234e567"
    expected["image"].update(tag=tag, registry=registry)
    if env == "dev":
        options = ["--replicas", "2"]
        expected["replicaCount"] = 2
    else:
        options = ["--min-replicas", "4", "--max-replicas", "8"]
        expected["autoscaling"].update(minReplicas=4, maxReplicas=8)
    result = generate(service, env, "--tag", tag, "--registry", registry, *options)
    assert result.returncode == 0, result.stderr
    assert source.read_bytes() == before
    assert yaml.safe_load(result.stdout) == expected

    profile = tmp_path / "generated.yaml"
    profile.write_text(result.stdout)
    subprocess.run(["helm", "lint", CHART, "-f", profile], check=True)
    rendered = subprocess.check_output(["helm", "template", service, CHART, "-n", env,
                                        "-f", profile], text=True)
    objects = {obj["kind"]: obj for obj in yaml.safe_load_all(rendered)}
    deployment = objects["Deployment"]["spec"]
    app = deployment["template"]["spec"]["containers"][0]
    assert app["image"] == f"{registry}/{service}:{tag}"
    if env == "dev":
        assert deployment["replicas"] == 2
        assert "HorizontalPodAutoscaler" not in objects
    else:
        assert "replicas" not in deployment
        hpa = objects["HorizontalPodAutoscaler"]["spec"]
        assert (hpa["minReplicas"], hpa["maxReplicas"]) == (4, 8)
        if service == "orchestrator-service":
            refs = [var["valueFrom"]["secretKeyRef"] for var in app["env"] if var["name"].startswith("DB_")]
            assert {ref["name"] for ref in refs} == {"orchestrator-db"}
            assert {ref["key"] for ref in refs} == {"url", "username", "password"}


@pytest.mark.parametrize("env,options", [
    ("dev", ["--replicas", "0"]), ("dev", ["--min-replicas", "2"]),
    ("prod", ["--replicas", "3"]), ("prod", ["--min-replicas", "7"]),
    ("prod", ["--max-replicas", "1"]), ("dev", ["--registry", "https://example.org"]),
    ("prod", ["--registry", "host:70000"]), ("dev", ["--registry", "user:pass@host"]),
])
def test_invalid_overrides_do_not_emit_yaml(env, options):
    result = generate("catalog-service", env, "--tag", "12345678", *options)
    assert result.returncode == 2
    assert not result.stdout
    assert "error:" in result.stderr


def test_rejects_mutable_tag_and_unknown_profile():
    assert generate("catalog-service", "dev", "--tag", "latest").returncode == 2
    assert generate("../other", "dev", "--tag", "abcde123").returncode == 2


def test_unmodified_profile_defaults_are_deterministic():
    options = ("orchestrator-service", "prod", "--tag", "00123456")
    first = generate(*options)
    second = generate(*options)
    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout
    profile = yaml.safe_load(first.stdout)
    assert profile["image"] == {"repository": "orchestrator-service", "tag": "00123456"}
    assert profile["autoscaling"] == {"enabled": True, "minReplicas": 3, "maxReplicas": 10}
