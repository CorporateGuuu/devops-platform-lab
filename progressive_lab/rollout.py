"""Bounded, measured HTTP rollout windows and fail-closed rollback."""
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from subprocess import SubprocessError
from threading import Lock, Thread
from time import monotonic

PATH = "/api/products"
SLOTS = ("blue", "green")
LIMIT = 64 * 1024


def valid_products(body):
    try:
        data = json.loads(body)
        return (isinstance(data, list) and len(data) == 3
                and {p["type"] for p in data} == {"imagery", "report", "map"}
                and all(isinstance(p["description"], str) and p["description"] for p in data))
    except (ValueError, TypeError, KeyError):
        return False


def fetch(port):
    """Only the catalog GET on an explicit loopback port; no redirects or proxies."""
    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", PATH, headers={"Accept": "application/json", "Connection": "close"})
        reply = conn.getresponse()
        body = reply.read(LIMIT + 1)
        if len(body) > LIMIT:
            return 502, b'{"error":"oversized upstream response"}', None
        return reply.status, body, reply.getheader("X-Lab-Slot")
    except (HTTPException, OSError):
        return 502, b'{"error":"upstream unavailable"}', None
    finally:
        conn.close()


class Router:
    """In-memory routing table for a single disposable, supervised exercise."""
    def __init__(self, blue, green):
        if any(type(p) is not int or not 1 <= p <= 65535 for p in (blue, green)) or blue == green:
            raise ValueError("two distinct loopback ports are required")
        self.ports = {"blue": blue, "green": green}
        self.lock = Lock()
        self.weight = self.sequence = 0

    def set_weight(self, green_percent):
        if type(green_percent) is not int or not 0 <= green_percent <= 100:
            raise ValueError("green weight must be an integer percentage")
        with self.lock:
            self.weight = green_percent
            self.sequence = 0

    def route(self):
        with self.lock:
            # Permute each 100-request cycle to avoid sending all green traffic first.
            slot = "green" if (self.sequence * 37) % 100 < self.weight else "blue"
            self.sequence += 1
        status, body, _ = fetch(self.ports[slot])
        return slot, status, body


@contextmanager
def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def gateway(router):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path != PATH:
                self.send_error(404)
                return
            slot, status, body = router.route()
            self.send_response(status)
            self.send_header("X-Lab-Slot", slot)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return serve(Handler)


@dataclass(frozen=True)
class Sample:
    slot: str
    ok: bool
    seconds: float


def collect(port, count, direct_slot=None):
    samples = []
    for _ in range(count):
        start = monotonic()
        status, body, slot = fetch(port)
        samples.append(Sample(direct_slot or slot, status == 200 and valid_products(body), monotonic() - start))
    return samples


def stats(samples):
    if not samples:
        return {"requests": 0, "errors": 0, "p95_ms": None}
    times = sorted(s.seconds for s in samples)
    return {"requests": len(samples), "errors": sum(not s.ok for s in samples),
            "p95_ms": round(times[math.ceil(len(times) * .95) - 1] * 1000, 3)}


def window(samples, weight):
    result = {slot: stats([s for s in samples if s.slot == slot]) for slot in SLOTS}
    result["unattributed"] = sum(s.slot not in SLOTS for s in samples)
    expected = {"blue": 100 - weight, "green": weight}
    # Strict small-window practice gate; not a statistically valid 30-day SLO.
    result["passed"] = result["unattributed"] == 0 and all(
        result[slot]["requests"] == count
        and (count == 0 or (count >= 10 and result[slot]["errors"] == 0
                            and result[slot]["p95_ms"] <= 500))
        for slot, count in expected.items())
    return result


class Rollout:
    def __init__(self, router, gateway_port, gate):
        self.router, self.port, self.gate = router, gateway_port, gate
        self.events = []

    def signal(self):
        try:
            value = self.gate()
            return "ok" if type(value) is int and value == 1 else "hold" if type(value) is int and value == 0 else "unknown"
        except (ValueError, OSError, HTTPException):
            return "unknown"

    def sample(self, label, weight):
        self.router.set_weight(weight)
        result = window(collect(self.port, 100), weight)
        self.events.append({"stage": label, "green_percent": weight, **result})
        return result["passed"]

    def rollback(self, reason):
        # Return all new requests to the original stable slot, then verify it.
        self.router.set_weight(0)
        restored = self.sample("rollback-verify", 0)
        return {"outcome": "rolled-back" if restored else "rollback-unverified",
                "reason": reason, "final_green_percent": self.router.weight, "events": self.events}

    def run(self, strategy, fault=None):
        if strategy not in ("canary", "blue-green"):
            raise ValueError("unknown rollout strategy")
        self.events = []
        if not self.sample("stable-baseline", 0):
            return self.rollback("stable baseline failed")
        signal = self.signal()
        self.events.append({"stage": "preflight-sre", "signal": signal})
        if signal != "ok":
            return self.rollback("SRE " + signal)
        if strategy == "blue-green":
            probe = stats(collect(self.router.ports["green"], 10, "green"))
            self.events.append({"stage": "green-preview", "green": probe})
            if probe["requests"] != 10 or probe["errors"] or probe["p95_ms"] > 500:
                return self.rollback("green preview failed")
            steps = (100,)
        else:
            steps = (10, 25, 100)
        for weight in steps:
            if fault is not None and weight == steps[0]:
                # A caller may inject a real failure immediately after routing changes.
                self.router.set_weight(weight)
                try:
                    fault()
                except (RuntimeError, OSError, SubprocessError):
                    return self.rollback("fault injection failed")
            if not self.sample("traffic-window", weight):
                return self.rollback("failed traffic window")
            signal = self.signal()
            self.events.append({"stage": "post-window-sre", "green_percent": weight, "signal": signal})
            if signal != "ok":
                return self.rollback("SRE " + signal)
        return {"outcome": "promoted", "reason": "all lab gates passed",
                "final_green_percent": self.router.weight, "events": self.events}
