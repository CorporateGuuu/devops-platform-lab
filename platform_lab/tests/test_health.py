import json
import subprocess
import sys

import pytest

from platform_lab.health import LABEL, assess

SERVICE = "catalog-service"


@pytest.fixture
def snapshot():
    metadata = {"namespace": "dev", "labels": {LABEL: SERVICE}}
    return {"kind": "List", "items": [
        {"kind": "Deployment", "metadata": {**metadata, "name": SERVICE, "generation": 3},
         "spec": {"replicas": 1},
         "status": {"observedGeneration": 3, "replicas": 1, "updatedReplicas": 1,
                    "readyReplicas": 1, "availableReplicas": 1}},
        {"kind": "Pod", "metadata": {**metadata, "name": "catalog-abc"},
         "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}],
                    "containerStatuses": [{"restartCount": 2, "state": {"running": {}}}]}}
    ]}


def run(*options, data=""):
    return subprocess.run([sys.executable, "-m", "platform_lab", "health", "-n", "dev",
                           "--service", SERVICE, *options], input=data, capture_output=True, text=True)


def test_json_success_excludes_other_namespaces_and_terminating_pods(snapshot):
    pod = snapshot["items"][1]
    for override in ({"namespace": "prod"}, {"deletionTimestamp": "2026-01-01T00:00:00Z"},
                     {"labels": {LABEL: "other"}}):
        snapshot["items"].append({"kind": "Pod", "metadata": {**pod["metadata"], **override}})
    result = run("--json", "--stdin", data=json.dumps(snapshot))
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["healthy"] is True
    assert report["pods"] == [{"name": "catalog-abc", "ready": True, "reason": "Running", "restarts": 2}]


@pytest.mark.parametrize("status", [
    {"observedGeneration": 2}, {"updatedReplicas": 0}, {"availableReplicas": 0},
    {"readyReplicas": 0}, {"replicas": 2},
    {"conditions": [{"type": "Progressing", "status": "False", "reason": "ProgressDeadlineExceeded"}]},
])
def test_incomplete_deployment_fails_even_with_ready_pod(snapshot, status):
    snapshot["items"][0]["status"].update(status)
    assert not assess(snapshot, "dev", SERVICE)["healthy"]


def test_running_does_not_mean_ready(snapshot):
    snapshot["items"][1]["status"]["conditions"][0]["status"] = "False"
    result = run("--stdin", data=json.dumps(snapshot))
    assert result.returncode == 1
    assert "NotReady Running restarts=2" in result.stdout


@pytest.mark.parametrize("container,reason", [
    ("containerStatuses", "CrashLoopBackOff"), ("initContainerStatuses", "ImagePullBackOff")
])
def test_waiting_reason_is_visible(snapshot, container, reason):
    snapshot["items"][1]["status"][container] = [{"state": {"waiting": {"reason": reason}}}]
    result = run("--stdin", data=json.dumps(snapshot))
    assert result.returncode == 1
    assert reason in result.stdout


def test_scaled_to_zero_and_empty_list_fail(snapshot):
    deployment = snapshot["items"].pop(0)
    deployment["spec"]["replicas"] = 0
    deployment["status"] = {"observedGeneration": 3}
    report = assess({"kind": "List", "items": [deployment]}, "dev", SERVICE)
    assert report["problems"] == ["Deployment scaled to zero"]
    empty = run("--stdin", "--json", data='{"kind":"List","items":[]}')
    assert empty.returncode == 1
    assert "Deployment missing" in json.loads(empty.stdout)["problems"]


@pytest.mark.parametrize("bad", ["{", "[]", "{}", '{"kind":"List","items":[{}]}'])
def test_invalid_snapshot_is_an_input_error(bad):
    result = run("--stdin", data=bad)
    assert result.returncode == 2
    assert not result.stdout
    assert "error:" in result.stderr and "Traceback" not in result.stderr


def test_no_kubectl_is_a_tool_error(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    result = run("--json")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "kubectl" in result.stderr


def test_cannot_mix_live_context_and_stdin(snapshot):
    result = run("--context", "kind-gitops-lab", "--stdin", data=json.dumps(snapshot))
    assert result.returncode == 2
    assert result.stdout == ""
