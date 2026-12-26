from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import json
import socket
import unittest

from progressive_lab.rollout import (Router, Rollout, gateway, serve, collect, window, Sample,
                                     valid_products, stats)
from progressive_lab.fixture import prometheus_fixture, SERVICE, NAMESPACE
from sre_lab.__main__ import read_signal

PRODUCTS = json.dumps([{"type": name, "description": name} for name in ("imagery", "report", "map")]).encode()


@contextmanager
def backend():
    state = {"healthy": True}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            body = PRODUCTS if state["healthy"] else b'{"error":"unavailable"}'
            self.send_response(200 if state["healthy"] else 503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    with serve(Handler) as port:
        yield port, state


class TestRollout(unittest.TestCase):
    def run_case(self, strategy, signal=1, fault=False, stable_fault=False, post_signal=None):
        with backend() as (blue, b), backend() as (green, g):
            router = Router(blue, green)
            calls = [signal]
            def metric():
                if post_signal is not None and len(calls) > 1:
                    return post_signal
                calls.append(signal)
                return signal
            def fail():
                g["healthy"] = False
                if stable_fault:
                    b["healthy"] = False
            with gateway(router) as port, prometheus_fixture(metric) as monitor:
                runner = Rollout(router, port, lambda: read_signal(f"http://127.0.0.1:{monitor}", SERVICE, NAMESPACE))
                result = runner.run(strategy, fail if fault else None)
                actual = collect(port, 10)
                self.assertTrue(all(s.slot == ("green" if result["final_green_percent"] else "blue") for s in actual))
                return result

    def test_exact_canary_and_promotion(self):
        r = self.run_case("canary")
        self.assertEqual("promoted", r["outcome"])
        stages = [x for x in r["events"] if x["stage"] == "traffic-window"]
        self.assertEqual([10, 25, 100], [x["green"]["requests"] for x in stages])
        self.assertEqual([90, 75, 0], [x["blue"]["requests"] for x in stages])

    def test_blue_green_preview_and_cutover(self):
        r = self.run_case("blue-green")
        self.assertEqual("promoted", r["outcome"])
        self.assertEqual(10, next(x["green"]["requests"] for x in r["events"] if x["stage"] == "green-preview"))
        self.assertEqual(100, r["final_green_percent"])

    def test_failed_canary(self):
        r = self.run_case("canary", fault=True)
        self.assertEqual("rolled-back", r["outcome"])
        self.assertEqual(0, r["final_green_percent"])
        failed = next(x for x in r["events"] if x["stage"] == "traffic-window")
        self.assertEqual(10, failed["green"]["errors"])
        self.assertTrue(r["events"][-1]["passed"])

    def test_failed_blue_green(self):
        r = self.run_case("blue-green", fault=True)
        self.assertEqual("rolled-back", r["outcome"])
        failed = next(x for x in r["events"] if x["stage"] == "traffic-window")
        self.assertEqual(100, failed["green"]["errors"])

    def test_rollback_unverified(self):
        r = self.run_case("canary", fault=True, stable_fault=True)
        self.assertEqual("rollback-unverified", r["outcome"])

    def test_hold_and_unknown(self):
        for signal, reason in [(0, "SRE hold"), (None, "SRE unknown")]:
            with self.subTest(signal=signal):
                r = self.run_case("canary", signal=signal)
                self.assertEqual("rolled-back", r["outcome"])
                self.assertEqual(reason, r["reason"])
                self.assertFalse(any(x["stage"] == "traffic-window" for x in r["events"]))

    def test_post_window_hold(self):
        r = self.run_case("canary", post_signal=0)
        self.assertEqual("rolled-back", r["outcome"])
        self.assertEqual("SRE hold", r["reason"])
        self.assertEqual(1, len([x for x in r["events"] if x["stage"] == "traffic-window"]))

    def test_wrong_payload(self):
        for body in (b"{}", b"[]", b"[1,2,3]", b"invalid", b'[{"type":"imagery","description":""}]'):
            self.assertFalse(valid_products(body))
        self.assertTrue(valid_products(PRODUCTS))

    def test_missing_or_wrong_traffic_samples(self):
        self.assertFalse(window([Sample("blue", True, .01)] * 100, 10)["passed"])
        self.assertFalse(window([Sample("blue", True, .01)] * 90 + [Sample(None, True, .01)] * 10, 10)["passed"])

    def test_latency_failure(self):
        self.assertFalse(window([Sample("blue", True, .01)] * 90 + [Sample("green", True, .51)] * 10, 10)["passed"])
        self.assertIsNone(stats([])["p95_ms"])

    def test_invalid_weights_and_ports(self):
        for ports in ((0, 10), (123, 123), (True, 2)):
            with self.assertRaises(ValueError):
                Router(*ports)
        router = Router(123, 124)
        for weight in (-1, 101, True, 2.5):
            with self.assertRaises(ValueError):
                router.set_weight(weight)

    def test_closed_candidate_connection(self):
        with backend() as (blue, _), socket.socket() as dead:
            dead.bind(("127.0.0.1", 0))  # Reserve the port without accepting connections.
            green = dead.getsockname()[1]
            router = Router(blue, green)
            with gateway(router) as port:
                result = Rollout(router, port, lambda: 1).run("canary")
                self.assertEqual("rolled-back", result["outcome"])
                self.assertEqual("failed traffic window", result["reason"])
                self.assertTrue(result["events"][-1]["passed"])

    def test_fault_injection_error_rolls_back(self):
        with backend() as (blue, _), backend() as (green, _):
            router = Router(blue, green)
            with gateway(router) as port:
                def fault():
                    raise RuntimeError("mock injection failure")
                result = Rollout(router, port, lambda: 1).run("canary", fault)
                self.assertEqual("rolled-back", result["outcome"])
                self.assertEqual("fault injection failed", result["reason"])

    def test_invalid_signal_type(self):
        r = self.run_case("canary", signal="nonnumeric")
        self.assertEqual("SRE unknown", r["reason"])


if __name__ == "__main__":
    unittest.main()
