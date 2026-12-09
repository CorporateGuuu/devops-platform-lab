# 02 · Observability: metrics, traces, dashboards and alerts

**Milestone 2 of the lab.** Before this, the services ran but you could only tell they were healthy by calling them yourself. Now they report on themselves, and the platform watches them.

---

## What it is (with an analogy)

Think of a hospital patient.

- **Metrics** are the bedside monitor: heart rate, blood pressure, oxygen, as numbers over time. Cheap to collect, always on, good at saying *something is wrong*.
- **Traces** are the patient's chart for one visit: admitted 09:02, bloods 09:10, X-ray 09:40, discharged 11:15. They say *where the time went* for one specific request.
- **Logs** are the nurses' notes: detailed sentences about what happened. Useful only if you can find the right page, which is what the trace ID is for.
- **Alerts** are the monitor beeping at the nurses' station, so nobody has to stare at the screen.
- **Dashboards** are the screen at the station that shows every bed at once.

Observability means you can answer "what is broken, for whom, and why" from the outside, without attaching a debugger to a production pod (which, on a cleared network, you usually can't do anyway).

## Why big programs do it this way

- **Dozens of services, a few people on call.** With ~80 applications nobody can watch them by hand. Every service exposes the same metrics in the same format, and one Prometheus watches them all. That only works because the platform team made it the default in the shared chart, which is what this milestone does.
- **Pull, not push.** Prometheus *pulls* (scrapes) `/actuator/prometheus` every 30 seconds. The app doesn't need to know where monitoring lives, and if a pod stops answering, that silence is itself a signal (`up == 0`).
- **Standards, not vendor lock-in.** Micrometer is to metrics what SLF4J is to logging: the code talks to Micrometer, and Micrometer formats for Prometheus (or CloudWatch, or Datadog). Traces use OpenTelemetry (OTLP), the open standard, so the backend (Jaeger, Tempo, AWS X-Ray) can change without touching the services.
- **Config lives with the code.** Alert rules and dashboards are files in Git, deployed by the same Helm chart as the service. They get reviewed, versioned and promoted dev → prod like everything else, and they can't silently drift because someone edited a dashboard by hand.
- **Alert on symptoms users feel.** The alerts here are error rate and latency (what callers experience) plus "can't see it at all". Not CPU at 80%, which might be perfectly fine.

## How it flows through this repo

```
 request ─► orchestrator-service pod
              │  Micrometer times it ─► http_server_requests_seconds_bucket{uri,status,...}
              │  NeedController counts it ─► needs_submitted_total{outcome,supplier}
              │  OpenTelemetry gives it a trace ID ─► written into every log line: [traceId-spanId]
              │
              ├── GET /actuator/prometheus ◄── Prometheus scrapes every 30s
              │        (found via ServiceMonitor; let in by NetworkPolicy)
              │             │
              │             ├─► PrometheusRule: error rate > 5%? p95 > 0.5s? nobody up?
              │             │        └─► Alertmanager ─► page / email / chat
              │             └─► Grafana dashboard (loaded from a ConfigMap)
              │
              └── spans (sampled) ─OTLP/HTTP─► OpenTelemetry Collector ─► Tempo / Jaeger / X-Ray
```

| Piece | File | What to notice |
|---|---|---|
| Dependencies | `orchestrator-service/pom.xml`, `catalog-service/pom.xml` | `micrometer-registry-prometheus` creates the endpoint; `micrometer-tracing-bridge-otel` + `opentelemetry-exporter-otlp` add tracing. Versions come from the Spring Boot parent, so no version numbers here |
| App config | `*/src/main/resources/application.yml` (`management:`) | `percentiles-histogram` publishes latency **buckets**; `application` tag on every series; sampling from `TRACING_SAMPLING_PROBABILITY` |
| Business metric | `NeedController.countSubmission` | Counts outcomes using only bounded tag values (see "cardinality" below) |
| Log correlation | `NeedController` `log.info(...)` | Spring Boot adds `[traceId-spanId]` to the log pattern automatically once tracing is on the classpath |
| Scraping | `deploy/helm/platform-service/templates/servicemonitor.yaml` | "Scrape every pod behind this Service on `/actuator/prometheus`" |
| Firewall | `templates/networkpolicy.yaml` | Extra ingress rule for the `monitoring` namespace, only when scraping is on |
| Alerts | `templates/prometheusrule.yaml` | Three rules; thresholds are values (`metrics.prometheusRule.*`), stricter in prod |
| Alert tests | `deploy/observability/alert-rules.test.yaml`, `scripts/check-alert-rules.sh` | `promtool test rules` feeds fake metric data to the real rendered rules and checks which alerts fire |
| Dashboard | `files/grafana-dashboard.json`, `templates/dashboard.yaml` | One JSON, stamped per service and namespace; Grafana's sidecar loads ConfigMaps labelled `grafana_dashboard: "1"` |
| Tracing wiring | `templates/deployment.yaml`, `deploy/environments/*/` | Sets `TRACING_SAMPLING_PROBABILITY` (dev 100%, prod 10%) and `MANAGEMENT_OTLP_TRACING_ENDPOINT` |
| Tests | `ObservabilityTest`, `CatalogApplicationTest`, `.github/workflows/ci.yml` | Endpoint content, OTel tracer, the CI smoke test greps real metrics and a `[traceId-spanId]` log line from the container |

Three ideas worth really understanding:

1. **Why histogram buckets, not percentiles.** Each pod could compute its own p95, but you cannot average p95s from three pods into a correct service p95. Buckets ("how many requests took ≤0.1s, ≤0.5s, ≤1s…") *can* be added up across pods, and then `histogram_quantile(0.95, sum by (le) (rate(..._bucket[5m])))` computes the real one. That's why the alert and the dashboard use that expression.
2. **`job` and `namespace` labels come from the scrape, not the app.** The ServiceMonitor makes Prometheus label every series with `job=<Service name>` and the namespace, so the same chart in dev and prod produces alerts that don't mix the two.
3. **Sampling.** Every request gets a trace ID (so logs are always correlated), but only a fraction of traces are *exported*. Prod keeps 10% because storing every span of every request is expensive; dev keeps 100% because you're debugging.

## What breaks in real life, and how you'd notice

| What happens | What you see | Where to look |
|---|---|---|
| NetworkPolicy blocks Prometheus | Pods are healthy but `PlatformServiceDown` fires; Prometheus target page says "context deadline exceeded" | `networkpolicy.yaml`, is the monitoring namespace allowed? |
| ServiceMonitor missing the `release` label | Nothing scraped, no error anywhere, dashboard empty | kube-prometheus-stack only selects ServiceMonitors with its label (`metrics.serviceMonitor.labels`) |
| Someone renames the Service port | Same silence: the ServiceMonitor points at port name `http` | `servicemonitor.yaml` vs `service.yaml` |
| **Cardinality explosion**: someone tags a metric with user ID, request ID or free text | Prometheus memory climbs, queries slow down, eventually OOM | Tag only bounded values; this repo deliberately does **not** tag with `productType` |
| `{{ $value }}` in an alert annotation without escaping | `helm template` fails or the annotation renders empty | Escape Prometheus templating inside Helm with ``{{`{{ $value }}`}}`` |
| Alert flaps (fires and clears every few minutes) | Pager fatigue, people start ignoring pages | The `for:` duration; promtool tests check the alert is pending, not firing, before it's held long enough |
| Health checks pollute the numbers | Error rate looks high when the readiness probe returns 503 during startup | Alerts and dashboard exclude `uri=~"/actuator.*"`; the promtool test proves it |
| Tracing collector down | Requests still work; a log line `Failed to export spans` appears; trace UI has gaps | Exporting is asynchronous and never fails the request; checked locally by pointing it at a closed port |
| All pods deleted | `up` series disappear, so `up == 0` has nothing to compare | `absent(up{...})` in the Down rule, tested in case 4b |

## Say it in an interview

"In my lab every Spring Boot service exposes Prometheus metrics through Micrometer and creates OpenTelemetry traces, and the shared Helm chart ships the monitoring with the service: a ServiceMonitor so Prometheus scrapes it, a PrometheusRule with three alerts (5xx rate, p95 latency from histogram buckets, and 'no target up', which uses `absent()` so it still fires when every pod is gone), and a Grafana dashboard as a ConfigMap. Thresholds are Helm values, stricter in prod. I unit-test the alert rules with `promtool test rules` against the rendered chart, so a broken PromQL expression fails CI instead of failing silently at 2 a.m. Every log line carries the trace ID, so going from an alert to a slow trace to the exact log lines is one search. I also kept tags low-cardinality on purpose, because one careless label with user input can take down Prometheus."
