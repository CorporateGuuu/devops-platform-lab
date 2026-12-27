"""Pure validation and arithmetic for the capacity drill."""

import re

CPU = re.compile(r"(0|[1-9][0-9]*)(m)?\Z")
MEMORY = re.compile(r"(0|[1-9][0-9]*)(Mi|Gi)\Z")


def cpu_millicores(value):
    if not isinstance(value, str) or not (match := CPU.fullmatch(value)):
        raise ValueError("expected whole cores or integer millicores")
    return int(match[1]) * (1 if match[2] else 1000)


def memory_mib(value):
    if not isinstance(value, str) or not (match := MEMORY.fullmatch(value)):
        raise ValueError("expected integral Mi or Gi")
    return int(match[1]) * (1024 if match[2] == "Gi" else 1)


def positive_int(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def reservation_plan(minimum, maximum, cpu_request, memory_request, cpu_limit, memory_limit):
    minimum = positive_int(minimum, "minimum replicas")
    maximum = positive_int(maximum, "maximum replicas")
    cpu, memory = cpu_millicores(cpu_request), memory_mib(memory_request)
    c_limit, m_limit = cpu_millicores(cpu_limit), memory_mib(memory_limit)
    if maximum < minimum or not 0 < cpu <= c_limit or not 0 < memory <= m_limit:
        raise ValueError("invalid replica bounds or resources")
    def at(count):
        return {"replicas": count, "cpuRequestMillicores": count * cpu, "memoryRequestMiB": count * memory,
                "cpuLimitMillicores": count * c_limit, "memoryLimitMiB": count * m_limit}
    return {"minimum": at(minimum), "maximum": at(maximum),
            "incrementalRequest": {"cpuMillicores": (maximum-minimum) * cpu,
                                   "memoryMiB": (maximum-minimum) * memory},
            "scope": "application containers only; requests are scheduler reservations, not usage or cloud prices"}


def nonnegative(value):
    return value if type(value) is int and value >= 0 else None


def hpa_snapshot(hpa, deployment, budget):
    """Absent, malformed, or inactive CPU metrics cannot satisfy a gate."""
    if not all(isinstance(x, dict) for x in (hpa, deployment, budget)):
        raise ValueError("expected Kubernetes objects")
    hs, ds, ps = (x.get("status", {}) for x in (hpa, deployment, budget))
    if not all(isinstance(x, dict) for x in (hs, ds, ps)):
        raise ValueError("invalid status")
    spec = hpa.get("spec", {})
    if not isinstance(spec, dict):
        raise ValueError("invalid HPA spec")
    minimum, maximum = nonnegative(spec.get("minReplicas")), nonnegative(spec.get("maxReplicas"))
    if minimum is None or maximum is None or not 1 <= minimum <= maximum:
        raise ValueError("invalid HPA bounds")
    metrics = hs.get("currentMetrics") or []
    utilization = None
    if isinstance(metrics, list):
        cpus = [x for x in metrics if isinstance(x, dict) and x.get("type") == "Resource"
                and isinstance(x.get("resource"), dict) and x["resource"].get("name") == "cpu"]
        if len(cpus) == 1 and isinstance(cpus[0]["resource"].get("current"), dict):
            utilization = nonnegative(cpus[0]["resource"]["current"].get("averageUtilization"))
    conditions = hs.get("conditions") or []
    active = isinstance(conditions, list) and any(
        isinstance(x, dict) and x.get("type") == "ScalingActive" and x.get("status") == "True" for x in conditions)
    current = nonnegative(hs.get("currentReplicas"))
    desired = nonnegative(hs.get("desiredReplicas"))
    ready = nonnegative(ds.get("readyReplicas", 0))
    replicas = nonnegative(ds.get("replicas", 0))
    allowed = nonnegative(ps.get("disruptionsAllowed"))
    healthy = nonnegative(ps.get("currentHealthy"))
    fresh_budget = (nonnegative(ps.get("observedGeneration")) is not None
                    and ps.get("observedGeneration") == budget.get("metadata", {}).get("generation"))
    return {"minimum": minimum, "maximum": maximum, "current": current, "desired": desired,
            "replicas": replicas, "ready": ready, "cpuUtilizationPercent": utilization,
            "metricsActive": bool(active and utilization is not None), "disruptionsAllowed": allowed,
            "budgetCurrentHealthy": healthy, "budgetObserved": fresh_budget}


def within_bounds(s):
    return all(type(s.get(k)) is int and s["minimum"] <= s[k] <= s["maximum"]
               for k in ("current", "desired")) and all(
                   type(s.get(k)) is int and 0 <= s[k] <= s["maximum"] for k in ("replicas", "ready"))


def settled_minimum(s, target, require_blocked_budget=True):
    n = s["minimum"]
    return (within_bounds(s) and s["metricsActive"] and s["cpuUtilizationPercent"] < target
            and all(s[k] == n for k in ("current", "desired", "replicas", "ready"))
            and (not require_blocked_budget or
                 (s["budgetObserved"] and s["disruptionsAllowed"] == 0 and s["budgetCurrentHealthy"] == n)))


def scaled(s):
    return (within_bounds(s) and s["metricsActive"] and s["ready"] > s["minimum"]
            and s["current"] > s["minimum"] and s["desired"] > s["minimum"]
            and s["budgetObserved"] and type(s["disruptionsAllowed"]) is int and s["disruptionsAllowed"] >= 1
            and s["budgetCurrentHealthy"] == s["ready"])
