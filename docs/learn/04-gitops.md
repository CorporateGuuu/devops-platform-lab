# 04 · GitOps with Argo CD

Fitzgerald, imagine you run a hotel. The reservation book says one room should be ready for a guest. Someone prepares two. A supervisor compares the rooms with the book, spots the extra room and puts it back into service. If the guest really needs two rooms, the lasting fix is to change the reservation.

In this practice lab, **Git** is the reservation book. **Kubernetes** runs the workloads. **Argo CD** is the supervisor. It repeatedly compares what Git says should exist with what the cluster is running. A difference is **drift**. Bringing them back into agreement is **reconciliation**.

## Why large programs use it

A pipeline can deploy successfully at noon and a manual edit can change the cluster at 12:05. A one-time deployment won’t notice. Argo CD keeps checking. A team can review a release as a small Git diff, identify who approved it, and undo it with a revert. CI can build and test images without holding credentials for a long-lived production cluster.

That puts real responsibility on the people who can edit the deployment branch. Protect it, review chart changes and control who can sync production. A bad change in Git can be applied just as reliably as a good one.

## Follow a release through this repo

1. CI builds an image. For a shared cluster, publish it under a unique commit tag and prevent overwrites in the registry. The lab’s GitHub workflow builds local images only.
2. Change `image.tag` in `deploy/environments/dev/catalog-service.yaml` in a PR. After merge, `deploy/argocd/dev/catalog-service.yaml` tells Argo CD to read `main`, render `deploy/helm/platform-service` and load that values file relative to the chart directory.
3. Argo CD uses the Application name as the Helm release name. The chart’s `templates/deployment.yaml` and `templates/service.yaml` use matching labels so traffic reaches the correct pods. Helm renders YAML. Argo CD applies and tracks the resources.
4. `deploy/argocd/project.yaml` restricts the source repository, the in-cluster destinations and the kinds of resources the Applications can create. Cluster setup owns namespaces and CRDs. Jenkins and GitLab still demonstrate direct Helm deployment into `dev` and `prod`. Keep those pipelines out of the GitOps namespaces.
5. After testing dev, copy the **same image tag** into `deploy/environments/prod/catalog-service.yaml` in a reviewed PR. Check the full diff before manually syncing `catalog-service-prod`. Both environments follow `main`, so changes to the shared chart also affect the next production sync.

| Environment | Namespace | What happens when Git changes |
|---|---|---|
| Dev | `gitops-dev` | Argo CD syncs automatically. Self-healing repairs manual edits. Pruning removes tracked resources taken out of the desired manifests. |
| Prod | `gitops-prod` | Argo CD reports differences and waits for a manual sync. Review deletions separately. Manual sync alone does not enforce a second approver. |

The same flow applies to `orchestrator-service`. These four Applications are installed directly. Edits to the AppProject or Application definitions require a reviewed `kubectl apply` again. The controller watches the chart and values through those definitions.

## Try it

**Without a cluster**, use Helm 3, Python, PyYAML and pytest from the repo root.

```bash
python -m pytest -q deploy/argocd/tests
```

**For a disposable smoke test**, use Linux with Docker, kind, kubectl, Git, curl, jq, Python 3.12, PyYAML, Java 21 and Maven 3.9+. Run from a clean revision pushed to the public lab repo. The cluster needs outbound access to GitHub and the container registries.

```bash
mvn -B -ntp -pl catalog-service -am package
scripts/test-gitops.sh
```

The script creates a fresh `gitops-lab` kind cluster, validates all four Applications against the Kubernetes API, then syncs only the dev catalog. It uses the pushed commit and a locally loaded image tagged with that commit, checks the [health CLI](07-python.md) against the live catalog and empty production namespace, scales the Deployment and waits for Argo CD to restore one replica. It deletes the test cluster on exit. Uncommitted chart edits are invisible to the controller.

**For hands-on practice after merge**, keep a separate session open and follow the steps below instead. Start from the repo root with a clean checkout of current `main`. Use a fresh cluster with no existing `gitops-lab` name.

```bash
kind create cluster --name gitops-lab --wait 120s
scripts/install-argocd-lab.sh

# Build the exact initial image revision from the dev values, outside the checkout.
# Use the current tag in that file if it has changed since this lesson.
tag=9fdf0e1e691a
build=$(mktemp -d)
git archive "$tag" | tar -x -C "$build"
(
  cd "$build"
  mvn -B -ntp -pl catalog-service -am package
  docker build --build-arg MODULE=catalog-service -t "ghcr.io/corporateguuu/catalog-service:$tag" .
)
kind load docker-image --name gitops-lab "ghcr.io/corporateguuu/catalog-service:$tag"
kubectl apply -f deploy/argocd/dev/catalog-service.yaml
kubectl -n argocd get applications -w
```

Wait for `Synced` and `Healthy`, then press Ctrl+C and try the [drift drill](../LAB-EXERCISES.md#gitops-drill-repair-a-manual-scale-change). Clean up with `kind delete cluster --name gitops-lab`. The initial tag names a source commit. Loading the local image works with the chart’s `IfNotPresent` policy and requires no GHCR push.

The installer uses Argo CD Core v3.3.8, which runs the controller without a web UI. It installs the ServiceMonitor and PrometheusRule API definitions only. Actual monitoring requires the monitoring stack. Trace export needs a collector. To run both dev services, build and load the orchestrator image the same way and apply `deploy/argocd/dev/`.

## Promotion and recovery

For the prod orchestrator, first follow the [JWT setup](08-security.md#try-it) to select a security-enabled image and configure the required `orchestrator-jwt` ConfigMap.

For a prepared production-like lab, make the images available to its nodes, configure metrics for the autoscaler, replace the example IRSA role and provision the `orchestrator-db` Secret with `url`, `username` and `password` outside Git. Apply `deploy/argocd/prod/` to register both Applications. Inspect the desired revision and the diff. With an authorized Argo CD CLI in Core mode and the current kubectl namespace set to `argocd`, use `argocd app diff catalog-service-prod --core` and `argocd app sync catalog-service-prod --core --revision "$reviewed_sha"` for the exact commit you reviewed. Repeat for the orchestrator when appropriate.

To roll back, revert the release change in Git, merge the revert and sync the reverted revision in prod. Check rollout health. Reverting a tag cannot undo a database migration. Keep the previous image available and check schema compatibility first.

## What breaks and how to notice

| What you see | Where to look |
|---|---|
| `OutOfSync` in prod | Compare Git with live state. A pending manual sync is expected after a release change. |
| `Synced` but `Degraded` | Kubernetes accepted the objects. Check pod events for image pull failures or missing Secrets, then probe failures and logs. |
| `ComparisonError` | Describe the Application. Check Git access, revision, chart path and relative values file. Reproduce with `helm template`. |
| Sync fails for a resource kind | Check the project allowlist and installed CRDs. A ServiceMonitor requires its API definition. |
| A manual fix keeps disappearing | Check dev self-healing. Change the desired values in Git for a lasting fix. In prod the HPA owns replica counts. |

## Say it in an interview

“In my practice lab, I used Argo CD to reconcile Helm manifests from Git. I can scale the dev catalog by hand and watch the controller restore the replica count. I promote the same image through a reviewed values change and keep production sync manual. When I troubleshoot, I check sync and health separately because the cluster can match Git while the application is failing.”
