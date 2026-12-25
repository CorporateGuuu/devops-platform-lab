# 07 · Python tools for Kubernetes health and Helm values

Fitzgerald, imagine opening a store. The schedule says three cashiers should be working. Three people have arrived, but only two registers can take payments. Are you ready for the morning rush?

The **values generator** prepares the schedule. The **health check** looks at the registers. A Kubernetes pod can be running while its application is still warming up or failing its readiness probe. That difference matters when you decide whether to send traffic to it.

## Why large programs use these tools

When many teams share a chart, a copy-and-paste mistake can drop a network rule or replace a reference to a database Secret. Starting from a reviewed service profile keeps those settings together. A shared health check also gives an engineer and a pipeline the same definition of a completed rollout. Exit codes let automation make a decision without reading a screen.

## Try it without a cluster

Run from the repository root with Python 3.12, PyYAML, pytest and Helm 3 on your path. If you need a Python environment, run these commands in Bash.

```bash
python3 -m venv "$HOME/.venvs/platform-lab"
source "$HOME/.venvs/platform-lab/bin/activate"
python -m pip install PyYAML pytest
python -m pytest -q platform_lab/tests
```

Generate a development file and inspect the rendered image and replica count.

```bash
work=$(mktemp -d)
tag=$(git rev-parse --short=12 HEAD)
python -m platform_lab values --service catalog-service --env dev \
  --tag "$tag" --replicas 2 > "$work/catalog.yaml"
helm lint deploy/helm/platform-service -f "$work/catalog.yaml"
helm template catalog-service deploy/helm/platform-service \
  -f "$work/catalog.yaml" --show-only templates/deployment.yaml
```

Try the production orchestrator and look for the minimum and maximum counts on its HorizontalPodAutoscaler (HPA).

```bash
python -m platform_lab values --service orchestrator-service --env prod \
  --tag "$tag" --registry mirror.example.org:5000/lab \
  --min-replicas 4 --max-replicas 8 > "$work/orchestrator.yaml"
helm template orchestrator-service deploy/helm/platform-service \
  -f "$work/orchestrator.yaml" --show-only templates/hpa.yaml
```

The registry is illustrative. These commands never pull an image or deploy anything. Before promotion, verify the image is published and reuse the tested tag. Tags must be 8–40 lowercase hexadecimal characters, matching this repo’s GitOps convention. The generator accepts the two charted services in dev and prod. Omit scaling options to retain the profile’s policy.

Write to a fresh file. Shell redirection can truncate a file before Python runs. Review the generated values as data, since YAML serialization changes formatting and drops comments. Argo CD reads the committed files under `deploy/environments/`, so previewing values has no effect on a live release.

## Check a running service

Use the [hands-on GitOps setup](04-gitops.md#try-it) with the dev catalog deployed. Your kubectl identity needs permission to list Deployments and pods in the selected namespace.

```bash
python -m platform_lab health --context kind-gitops-lab \
  --namespace gitops-dev --service catalog-service
echo "$?"
```

Use `--json` for a machine-readable report. Omit `--context` to use the current kubectl context. For a repeatable offline check, replay the same Kubernetes List from standard input.

```bash
set -o pipefail
kubectl --context kind-gitops-lab -n gitops-dev get deployments,pods \
  -l app.kubernetes.io/name=catalog-service -o json |
  python -m platform_lab health -n gitops-dev --service catalog-service --stdin --json
```

Treat saved Kubernetes data as sensitive. Raw pod specs can contain environment values. The report only includes selected health fields. An offline result describes the capture time.

| Exit | Meaning | What to do |
|---|---|---|
| 0 | The requested rollout is complete and its pods are ready | Continue to a functional request or smoke test |
| 1 | The workload is missing, scaled to zero, still rolling out or unhealthy | Inspect the reported counts, pod reasons and events |
| 2 | The check could not run or the arguments or data were invalid | Check the context, permissions, kubectl, input format or values options |

A single observation can catch a normal rollout mid-change. Wait for the rollout and check again. A restart count is useful history. A recovered pod can still be ready. The CLI assumes one Deployment per service label in a namespace and excludes terminating objects. It cannot prove that a user request succeeds.

## Follow the code

1. `platform_lab/__main__.py` parses the subcommand and options. It reserves standard output for the result and sends usage errors to standard error.
2. `platform_lab/values.py` reads `deploy/environments/<env>/<service>.yaml`, checks image and scaling options, and prints a complete values file. A numeric-looking tag stays a string. The chart in `deploy/helm/platform-service/` supplies defaults for omitted keys.
3. `platform_lab/health.py` calls kubectl with a namespace, a label selector and a timeout, or reads a List from stdin. It compares the desired generation with the one the controller observed, checks updated, ready and available counts, and examines individual pods.
4. `platform_lab/tests/` exercises both commands and passes generated YAML through real Helm lint and template commands. The GitOps job in `.github/workflows/ci.yml` also runs `scripts/test-gitops.sh` against a disposable kind cluster.

## What breaks and how to notice

| Symptom | First check |
|---|---|
| Running pod, exit 1 | Inspect the Ready condition and startup or readiness probe. Try the [offline drill](../LAB-EXERCISES.md#python-drill-running-but-unready). |
| `ImagePullBackOff` | Compare the rendered image path and tag with the registry and check pull permissions. |
| `CrashLoopBackOff` | Inspect the previous container logs and pod events. |
| Deployment missing | Confirm the namespace and service label. An empty selection cannot establish health. |
| `Forbidden` | Verify the current identity with `kubectl auth can-i list pods -n gitops-dev` and repeat for `deployments.apps`. |
| Generator rejects a replica option | Dev uses a fixed count. Production uses HPA bounds. Check both bounds even if you only changed one. |

## Say it in an interview

“In my practice lab I wrote a Python CLI that checks a Deployment and its pods. I compare the generation and rollout counts, then look at readiness and container failure reasons. I give automation a different exit code when it can’t read the cluster. I also generate Helm values from reviewed environment files and test what Helm renders, including the HPA limits and database Secret references. That lets me catch configuration mistakes before a rollout.”
