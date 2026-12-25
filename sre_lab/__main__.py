"""Read a fresh SLO release-review signal from loopback Prometheus."""

import argparse
from http.client import HTTPException
import json
import math
import re
import sys
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
METRIC = "platform_service:slo_release_gate:ready"


class UnknownSignal(ValueError):
    """Missing, ambiguous, stale or invalid monitoring evidence."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise UnknownSignal("Prometheus redirected the request")


def query_url(base, service, namespace):
    if not NAME.fullmatch(service) or not NAME.fullmatch(namespace):
        raise UnknownSignal("Expected Kubernetes-style service and namespace names")
    try:
        parsed = urlsplit(base)
        port = parsed.port
    except ValueError as exc:
        raise UnknownSignal("Malformed Prometheus URL") from exc
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1")
            or not port or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise UnknownSignal("Use an explicit loopback HTTP port-forward, not a remote or authenticated URL")
    selector = f'{METRIC}{{service="{service}",namespace="{namespace}"}}'
    # Prometheus's instant query can otherwise return an old sample within its
    # lookback window. One-minute rule groups must have evaluated within 3 minutes.
    expression = f'{selector} and (time() - timestamp({selector}) < 180)'
    return base.rstrip("/") + "/api/v1/query?" + urlencode({"query": expression})


def parse_signal(payload, service, namespace):
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise UnknownSignal("Prometheus returned an unsuccessful query")
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("resultType") != "vector":
        raise UnknownSignal("Expected an instant vector, not a range or scalar")
    result = data.get("result")
    if not isinstance(result, list) or len(result) != 1:
        raise UnknownSignal("Missing or ambiguous SLO gate (no usable request data or stale recording rule)")
    sample = result[0]
    if not isinstance(sample, dict) or not isinstance(sample.get("metric"), dict):
        raise UnknownSignal("Malformed metric sample")
    labels = sample["metric"]
    if (labels.get("service") != service or labels.get("namespace") != namespace
            or labels.get("__name__") != METRIC):
        raise UnknownSignal("Unexpected metric or service/namespace labels")
    value = sample.get("value")
    if (not isinstance(value, list) or len(value) != 2
            or type(value[0]) not in (int, float) or not isinstance(value[1], str)):
        raise UnknownSignal("Malformed metric value")
    try:
        timestamp, gate = float(value[0]), float(value[1])
    except (ValueError, TypeError, OverflowError) as exc:
        raise UnknownSignal("Non-numeric signal") from exc
    if not math.isfinite(timestamp) or timestamp <= 0 or gate not in (0, 1):
        raise UnknownSignal("Invalid sample timestamp or non-binary gate")
    return int(gate)


def read_signal(base, service, namespace):
    url = query_url(base, service, namespace)
    # Disable environment proxies and redirects; this tool needs only a local,
    # explicitly forwarded read endpoint and does not carry credentials.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(Request(url, headers={"Accept": "application/json"}), timeout=5) as response:
        if response.status != 200:
            raise UnknownSignal(f"Prometheus returned HTTP {response.status}")
        payload = response.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise UnknownSignal("Unexpectedly large query response")
        return parse_signal(json.loads(payload), service, namespace)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus-url", default="http://127.0.0.1:9090")
    parser.add_argument("--service", required=True)
    parser.add_argument("--namespace", required=True)
    args = parser.parse_args(argv)
    try:
        gate = read_signal(args.prometheus_url, args.service, args.namespace)
    except (UnknownSignal, URLError, HTTPException, OSError, ValueError) as exc:
        print(f"UNKNOWN: {exc}", file=sys.stderr)
        return 2
    if gate == 0:
        print("HOLD: observed error budget is spent or a sustained burn condition is present.")
        return 1
    print("SLO OK: observed budget and burn checks pass. This is not deployment authorization.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
