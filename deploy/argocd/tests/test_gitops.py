"""Render the sources declared by Argo CD, including their real release names."""

from pathlib import Path
import re
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[3]
ARGO = ROOT / "deploy/argocd"
REPO = "https://github.com/CorporateGuuu/devops-platform-lab.git"
SERVER = "https://kubernetes.default.svc"
SERVICES = ("catalog-service", "orchestrator-service")
ENVS = ("dev", "prod")
PROJECT = yaml.safe_load((ARGO / "project.yaml").read_text())


def test_project_scope_and_coverage():
    assert PROJECT["kind"] == "AppProject"
    assert PROJECT["metadata"] == {"namespace": "argocd", "name": "platform-lab"}
    spec = PROJECT["spec"]
    assert spec["sourceRepos"] == [REPO]
    assert spec["destinations"] == [
        {"server": SERVER, "namespace": f"gitops-{env}"} for env in ENVS
    ]
    assert spec["clusterResourceWhitelist"] == []
    assert set(ARGO.glob("*/*.yaml")) == {
        ARGO / env / f"{svc}.yaml" for env in ENVS for svc in SERVICES
    }


@pytest.mark.parametrize("env", ENVS)
@pytest.mark.parametrize("service", SERVICES)
def test_application(env, service):
    app = yaml.safe_load((ARGO / env / f"{service}.yaml").read_text())
    name = f"{service}-{env}"
    assert app["kind"] == "Application"
    assert app["metadata"] == {"namespace": "argocd", "name": name}
    spec = app["spec"]
    assert spec["project"] == PROJECT["metadata"]["name"]
    destination = spec["destination"]
    assert destination == {"server": SERVER, "namespace": f"gitops-{env}"}
    policy = {"syncOptions": ["FailOnSharedResource=true"]}
    if env == "dev":
        policy["automated"] = {"prune": True, "selfHeal": True}
    assert spec["syncPolicy"] == policy

    source = spec["source"]
    assert source["repoURL"] == REPO
    assert source["targetRevision"] == "main"
    assert source["path"] == "deploy/helm/platform-service"
    assert source["helm"] == {"valueFiles": [f"../../environments/{env}/{service}.yaml"]}
    chart = ROOT / source["path"]
    values = chart / source["helm"]["valueFiles"][0]
    tag = yaml.safe_load(values.read_text())["image"]["tag"]
    assert re.fullmatch(r"[0-9a-f]{8,40}", tag)

    output = subprocess.check_output([
        "helm", "template", name, chart, "--namespace", destination["namespace"], "-f", values
    ], text=True)
    resources = list(yaml.safe_load_all(output))
    allowed = PROJECT["spec"]["namespaceResourceWhitelist"]
    for obj in resources:
        group = obj["apiVersion"].rpartition("/")[0]
        assert {"group": group, "kind": obj["kind"]} in allowed
        assert obj["metadata"].get("namespace", destination["namespace"]) == destination["namespace"]

    deployment, = (obj for obj in resources if obj["kind"] == "Deployment")
    assert deployment["metadata"]["name"] == service
    pod = deployment["spec"]["template"]
    assert pod["spec"]["containers"][0]["image"] == f"ghcr.io/corporateguuu/{service}:{tag}"
    svc, = (obj for obj in resources if obj["kind"] == "Service")
    assert svc["spec"]["selector"] == pod["metadata"]["labels"]
    assert svc["spec"]["selector"]["app.kubernetes.io/instance"] == name
    kinds = {obj["kind"] for obj in resources}
    assert {"NetworkPolicy", "ServiceMonitor", "PrometheusRule"} <= kinds
    assert ("HorizontalPodAutoscaler" in kinds) == (env == "prod")
    assert ("replicas" in deployment["spec"]) == (env == "dev")
