# Site reliability engineering: objectives, error budgets and incidents

Imagine a repair counter that promises to process almost every valid request.
A manager needs to know how many requests failed, what the target is, and how
quickly the shop is spending its allowance for failures. A single bad minute
does not necessarily justify closing the counter, but a continuing rush of
failures needs someone to intervene.

- A **service level indicator (SLI)** is what we measure.
- A **service level objective (SLO)** is a target for that measure over a named window.
- An **error budget** is the allowance implied by the objective.
- A **service level agreement (SLA)** is a distinct commitment to the customer,
  normally with defined consequences. This lab has no SLA.

On larger programs, engineering and operations share the SLO. They decide
how aggressively to ship changes and what to do during incidents. Monitoring
alone does not make that decision. Versioned rules, an explicit objective,
a clear response policy and repeated verification help.

## Define the lab's objective

The default objective is 99.9% HTTP request availability over observed samples
in a rolling 30-day lookback. Adjust the objective using
`metrics.slo.availabilityObjective` in the chart. Only instrumented requests
with a route tag matching `/api(/.*)?`, the correct service job and release
namespace are eligible.

**Good requests** are all eligible requests other than HTTP 5xx. A valid 422
in this lab can mean that no supplier can fulfill a need; it is not necessarily
a server outage. This definition deliberately does not detect every kind of
user-visible failure: a 4xx can be a service problem, an HTTP 200 can return
wrong or stale data, and a request that never reaches the application is not
represented. Use the existing end-to-end portal, search and readiness checks
as additional evidence, and design client-side or gateway SLIs before using
this metric as a production availability commitment.

Let E be the fraction of eligible observed requests returning 5xx, and
T the target as a fraction:

- Availability SLI = 1 - E.
- Allowed error fraction = 1 - T (0.001 at a 99.9% objective).
- Remaining error budget fraction = 1 - E / (1 - T). Negative means overspent.
- Burn rate = E / (1 - T). At 1x, the error rate equals the budget allowance.

For 100,000 eligible requests, 99.9% permits 100 errors over the objective
window. If 50 errors occur, half the budget remains. A 2% error ratio burns
at about 20x the budget rate. Request-based budgets are not minutes of
downtime. These calculations use observations, not an estimate of total
calendar time.

## Follow a request through the rules

1. The Spring Boot services expose Micrometer counters at
   `/actuator/prometheus`. The ServiceMonitor template scrapes them.
2. `deploy/helm/platform-service/templates/slo-rule.yaml` renders a separate
   PrometheusRule when chart monitoring and SLO rules are enabled. The rules
   calculate per-replica counter rates before summation (counter resets
   are handled by Prometheus). They explicitly scope service and namespace.
   The zero fallback for a missing 5xx series applies only with observed
   eligible request traffic. Zero eligible requests or missing telemetry
   produces no error ratio instead of inventing perfect availability.
3. Record the error ratio over 5m, 30m, 1h, 6h and 30d, the burn rates for the
   four shorter windows, and the observed 30d availability and remaining
   budget. The PrometheusRule runs at a one-minute interval.
4. Fast-burn alert: both 1h and 5m exceed 14.4x for two minutes. This is a
   critical signal. Slow-burn alert: both 6h and 30m exceed 6x for five
   minutes, a warning. At constant request volume, these rates approximate
   2% of a 30-day budget in an hour and 5% in six hours. Volumes vary, so
   those percentages are illustrations rather than measured consumption.
   Budget exhaustion alerts separately after five minutes.
5. `deploy/helm/platform-service/files/grafana-dashboard.json` shows the
   observed availability, objective, remaining budget, review signal and
   four burn rate series. Dashboards have a stable namespace/service UID
   so dev and prod do not replace each other's dashboards.
6. The review signal is 1 only when the observed error budget is positive
   and neither multi-window burn condition holds. It is 0 for a hold. It
   is absent when any required window is absent. Unlike the alerts it
   does not wait for their `for` duration, so a sustained-burn condition
   can hold a release review before a page fires.
7. `python -m sre_lab` performs a read-only instant Prometheus query,
   rejecting stale (older than three minutes), missing, ambiguous, malformed
   or incorrectly scoped gate values. Exit 0 means the SLO review signal
   is favorable, 1 means hold and 2 means unknown. None is a deployment
   action. The operator must still check application correctness,
   tests, security, approvals and any incident.

## Run the tests

With Helm 3, promtool (CI uses 2.54.1), yq and Python 3.12 installed:

```bash
scripts/check-alert-rules.sh
python -m unittest discover -s sre_lab/tests -v
```

The first command renders the ordinary operational alerts and the new SLO
rule through Helm, checks the PromQL and evaluates synthetic metric scenarios
using promtool. They check healthy responses with missing 5xx, namespace
and actuator exclusions, fast and slow burns, recovery of the short
windows, missing/zero traffic and counter resets. They do not wait 30 real
days. The second command checks the CLI against malformed, missing,
wrong-scope, hold and good responses, including an actual loopback HTTP
request, redirect refusal and dashboard query shape.

With a monitoring-enabled disposable cluster and actual API traffic, inspect
the dashboard or port-forward the reviewed local Prometheus service. Supply
its real service name and correct cluster context:

```bash
python -m sre_lab --prometheus-url http://127.0.0.1:9090 --service catalog-service --namespace lab
echo $?
```

This example assumes Prometheus is already forwarded to loopback port 9090.
The `lab` namespace is a test label; use the chart's namespace in a real
lab deployment. The command rejects remote URLs and never sends credentials.

## What breaks and how to notice

| Signal | What to check |
|---|---|
| Fast burn | Check customer-facing symptoms, releases, traces, database/search dependencies and error rates. |
| Slow burn | Review failure trends, regressions and capacity; assign an owner. |
| Burn clears but budget is negative | Keep the risky-release hold; continue monitoring and agree on reliability work. |
| No gate/readout | Check rule selection, service/namespace labels, traffic, scraping, rule evaluation and retention. |
| SLO green but requests fail externally | The SLI may not see gateway, DNS, auth or semantic failures. Validate from the user path. |
| Dashboard missing | Check Grafana sidecar labeling, Prometheus datasource and namespace and service scope. |

The [incident runbook](../SRE-INCIDENT-RUNBOOK.md) explains triage,
communication, rollback decisions, verification and blameless follow-up.
The previous disaster recovery guide covers recovery of data and stateless
deployments; RPO/RTO are different from SLO error budgets.

## Boundaries and production decisions

The 30-day calculations use available samples in that lookback, not a proof
of thirty complete days of coverage. Configure retention beyond 30 days
and validate continuity and actual request coverage in production. Fresh
rule evaluation does not prove underlying instrumentation is complete.
There is no minimum traffic beyond a positive denominator, so a small
number of errors may cause noisy burn alerts; tune a reviewed traffic
policy and synthetic checks for real low-volume services. The original
p95 latency alert is still useful, but it is not a latency SLO. Alert
routing, paging, incident staffing, a customer SLA, and rules for release
exceptions need actual owners. No production cluster or service is modified
by running the offline tests or the reader.

## Say it in an interview

"In my practice lab I turned a Micrometer request counter into a 99.9%
availability SLO and an observed rolling error budget. I used paired long
and short burn windows to identify active incidents rather than simply
paging on a historical error spike. I tested Prometheus rules against
healthy, high-error, reset, recovered and no-data scenarios. I also exposed
an advisory fail-closed gate and an incident runbook. For a real program
I'd negotiate the user-facing SLI and release policy with service owners,
verify retention and coverage, and supplement this with gateway or
external synthetic measurements before automating release decisions."
