# SRE incident response runbook — practice lab

This is a rehearsal guide, not permission to page a real team, deploy to a
production cluster, or change live data. Agree on real on-call ownership,
severity definitions, communications and approval gates before using it
outside the lab.

## Detect and classify

| Signal | Lab severity | Response |
|---|---|---|
| PlatformServiceSLOFastBurn | Critical | Investigate now; check user-facing availability and recent changes. |
| PlatformServiceSLOSlowBurn | Warning | Assign investigation and decide whether to pause risky changes. |
| PlatformServiceSLOBudgetExhausted | Warning | Hold risky-release review; plan reliability work and review exceptions. |
| PlatformServiceDown | Critical | Confirm service reachability, scrape reachability and scope. |
| Missing or stale gate | Unknown | Do not treat as healthy; restore observability or validate manually. |

The SLO counts observed instrumented API requests. It is not complete customer
journey availability. Confirm symptoms with a harmless read through the
actual intended access path. Check trusted dashboards; never send a mutating
test request to a live customer account.

## Triage

1. Establish incident ownership, record detection time, affected
   service/namespace/environment, business impact and severity. Distinguish
   an alert from corroborated impact.
2. Check the 5m/1h and 30m/6h burn panels, observed 30d budget, scrape health,
   request count and per-status/latency graphs. A healthy scrape is not proof
   that customer requests succeed.
3. Verify Git/Argo CD revision and current rollout; inspect readiness,
   logs and trace IDs for sample failing requests. In an authorized
   disposable cluster, specify the verified context and namespace.

```bash
# Set these to the reviewed lab names before use (read-only).
kubectl --context "$LAB_CONTEXT" -n "$LAB_NAMESPACE" get deployment,pods,events
kubectl --context "$LAB_CONTEXT" -n "$LAB_NAMESPACE" rollout status deployment/catalog-service --timeout=30s
kubectl --context "$LAB_CONTEXT" -n "$LAB_NAMESPACE" logs deployment/catalog-service --tail=100
python -m sre_lab --service catalog-service --namespace "$LAB_NAMESPACE"
```

4. Form a hypothesis and test the least risky read-only check first:
   a bad revision, PostgreSQL connection exhaustion, a missing Elasticsearch
   snapshot, supplier/catalog dependency outage, network policy or changed
   workload. Compare timestamps, not just dashboard colors.
5. Record the hypothesis, evidence, next action and owner. Communicate
   verified impact and the next update time; do not invent impact or ETA.

## Mitigate safely

- If a recent release is conclusively implicated, propose rollback to the
  reviewed known-good image/revision; get the appropriate approval and use
  the existing GitOps release workflow. Avoid ad hoc production mutations.
- If the catalog is unavailable, inspect the last searchable snapshot and
  freshness. Use the existing resilience approach only within agreed
  staleness limits; never pretend stale data is current.
- For lost data, follow [the recovery guide](learn/10-disaster-recovery.md)
  in a disposable copy; production restore requires an approved plan.
- If telemetry is lost, restore scraping/rule evaluation and independently
  validate the service. Missing data is unknown, not a green signal.
- Stop if an action would affect actual customer records, secrets or money
  or requires access/approval not supplied.

## Verify and close

Confirm the intended user/API behavior, measured error rate and latency,
healthy deployment revision, and that active short-window burn conditions
clear. An exhausted error budget may remain after mitigations: agree with
service owners on reliability work or a documented exception before a
risky release. The advisory CLI does not authorize deployments.

Record the evidence and preserve traces/logs appropriate for the environment,
without duplicating secrets or customer identifiers. Example incident record:

| Field | Fill with verified evidence |
|---|---|
| Detected | UTC timestamp and alert |
| Impact | Affected users/requests and scope or unknown |
| Initial hypothesis | Evidence, assumptions |
| Mitigation | Approved action and revision |
| Recovery | Verified checks, recovery timestamp |
| Budget | Observed error budget, burn and coverage limits |
| Follow-up | Owner, due date, status |

## Blameless follow-up

Capture a factual timeline, contributing conditions, what worked and what
failed. Pick a small number of measurable actions, assign an owner and due
date, and verify the fix through a rehearsal. Focus on system and process
improvements rather than fault-finding against individuals. Re-evaluate
the SLI, traffic volume, synthetic checks and runbook after the exercise.
