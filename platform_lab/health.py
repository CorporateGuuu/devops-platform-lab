"""Inspect one chart release using a single kubectl invocation or a saved List."""

import json
import subprocess
import sys

LABEL = "app.kubernetes.io/name"


def read_resources(namespace, service, context, stdin):
    if stdin:
        return json.load(sys.stdin)
    command = ["kubectl", "get", "deployments,pods", "--namespace", namespace,
               "--selector", f"{LABEL}={service}", "--output=json", "--request-timeout=10s"]
    if context:
        command.append(f"--context={context}")
    result = subprocess.run(command, text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"kubectl exited with {result.returncode}")
    return json.loads(result.stdout)


def pod_status(pod):
    status = pod.get("status", {})
    containers = status.get("initContainerStatuses", []) + status.get("containerStatuses", [])
    waiting = [c["state"]["waiting"].get("reason", "Waiting")
               for c in containers if "waiting" in c.get("state", {})]
    phase = status.get("phase", "Unknown")
    ready = any(c["type"] == "Ready" and c["status"] == "True"
                for c in status.get("conditions", []))
    return {
        "name": pod["metadata"]["name"],
        "ready": phase == "Running" and ready and not waiting,
        "reason": ", ".join(waiting) or status.get("reason") or phase,
        "restarts": sum(c.get("restartCount", 0) for c in containers),
    }


def assess(resources, namespace, service):
    if (not isinstance(resources, dict) or resources.get("kind") != "List"
            or not isinstance(resources.get("items"), list)):
        raise ValueError("expected a Kubernetes List from kubectl get deployments,pods -o json")

    deployment = None
    pods = []
    for item in resources["items"]:
        meta = item["metadata"]
        if (meta["namespace"] != namespace or meta.get("labels", {}).get(LABEL) != service
                or meta.get("deletionTimestamp")):
            continue
        if item["kind"] == "Deployment" and meta["name"] == service:
            deployment = item
        elif item["kind"] == "Pod":
            pods.append(pod_status(item))

    problems = []
    replicas = {}
    if deployment is None:
        problems.append("Deployment missing")
    else:
        status = deployment.get("status", {})
        desired = deployment["spec"]["replicas"]
        replicas = {"desired": desired, "updated": status.get("updatedReplicas", 0),
                    "ready": status.get("readyReplicas", 0), "available": status.get("availableReplicas", 0)}
        if desired == 0:
            problems.append("Deployment scaled to zero")
        if status.get("observedGeneration", 0) < deployment["metadata"]["generation"]:
            problems.append("Controller has not observed the latest generation")
        if any(count != desired for count in replicas.values()) or status.get("replicas", 0) != desired:
            problems.append("Rollout incomplete")
        if len(pods) != desired:
            problems.append(f"Expected {desired} active pods, found {len(pods)}")
        for condition in status.get("conditions", []):
            if (condition["type"], condition["status"]) in {
                ("Progressing", "False"), ("ReplicaFailure", "True"), ("Available", "False")
            }:
                problems.append(condition.get("reason") or condition["type"])

    if any(not pod["ready"] for pod in pods):
        problems.append("Pod not ready")
    return {"namespace": namespace, "service": service, "healthy": not problems,
            "replicas": replicas, "pods": sorted(pods, key=lambda p: p["name"]), "problems": problems}


def display(report):
    state = "HEALTHY" if report["healthy"] else "UNHEALTHY"
    print(f"{state} {report['namespace']}/{report['service']}")
    if report["replicas"]:
        print("  " + " ".join(f"{k}={v}" for k, v in report["replicas"].items()))
    for pod in report["pods"]:
        ready = "Ready" if pod["ready"] else "NotReady"
        print(f"  {pod['name']} {ready} {pod['reason']} restarts={pod['restarts']}")
    for problem in report["problems"]:
        print(f"  - {problem}")
