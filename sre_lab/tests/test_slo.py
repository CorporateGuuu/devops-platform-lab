"""Regression tests for a read-only and fail-closed release-review signal."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from http.client import BadStatusLine
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from sre_lab.__main__ import METRIC, UnknownSignal, main, parse_signal, query_url, read_signal


def vector(value=1, *, service="catalog-service", namespace="lab"):
    return {"status": "success", "data": {"resultType": "vector", "result": [
        {"metric": {"__name__": METRIC, "service": service, "namespace": namespace},
         "value": [1_700_000_000, str(value)]}
    ]}}


class SloTest(unittest.TestCase):
    def test_ok_and_hold(self):
        self.assertEqual(parse_signal(vector(1), "catalog-service", "lab"), 1)
        self.assertEqual(parse_signal(vector(0), "catalog-service", "lab"), 0)

    def test_missing_and_ambiguous_vectors_fail_closed(self):
        for result in ([], vector()["data"]["result"] * 2):
            payload = vector()
            payload["data"]["result"] = result
            with self.assertRaises(UnknownSignal):
                parse_signal(payload, "catalog-service", "lab")

    def test_wrong_service_or_namespace_is_unknown(self):
        for payload in (vector(service="search-service"), vector(namespace="prod")):
            with self.assertRaises(UnknownSignal):
                parse_signal(payload, "catalog-service", "lab")

    def test_invalid_values_are_unknown(self):
        for value in ("NaN", "Inf", -1, 2, 0.3):
            with self.subTest(value=value), self.assertRaises(UnknownSignal):
                parse_signal(vector(value), "catalog-service", "lab")

    def test_invalid_api_response_is_unknown(self):
        for payload in (None, {"status": "error"}, {"status": "success", "data": {"resultType": "matrix"}},
                        {"status": "success", "data": {"resultType": "vector", "result": [None]}}):
            with self.subTest(payload=payload), self.assertRaises(UnknownSignal):
                parse_signal(payload, "catalog-service", "lab")

    def test_query_is_scoped_and_checks_sample_freshness(self):
        url = query_url("http://127.0.0.1:9090", "catalog-service", "lab")
        parsed = urlsplit(url)
        self.assertEqual(parsed.path, "/api/v1/query")
        expression = parse_qs(parsed.query)["query"][0]
        self.assertIn('service="catalog-service",namespace="lab"', expression)
        self.assertIn("time() - timestamp(", expression)
        self.assertIn("< 180", expression)

    def test_remote_url_and_promql_injection_rejected(self):
        for url in ("https://example.org:9090", "http://localhost:9090", "http://127.0.0.1",
                    "http://user@127.0.0.1:9090", "http://127.0.0.1:9090/path",
                    "http://127.0.0.1:9090?x=1"):
            with self.subTest(url=url), self.assertRaises(UnknownSignal):
                query_url(url, "catalog-service", "lab")
        for name in ('catalog"}', "", "Catalog", "bad-"):
            with self.subTest(name=name), self.assertRaises(UnknownSignal):
                query_url("http://127.0.0.1:9090", name, "lab")

    def test_real_loopback_http_query_and_refused_redirect(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.server.redirect:
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:1/")
                    self.end_headers()
                    return
                self.server.path_seen = self.path
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(vector()).encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.redirect = False
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(read_signal(base, "catalog-service", "lab"), 1)
                self.assertTrue(server.path_seen.startswith("/api/v1/query?"))
                server.redirect = True
                with self.assertRaisesRegex(UnknownSignal, "redirected"):
                    read_signal(base, "catalog-service", "lab")
            finally:
                server.shutdown()
                thread.join()

    def test_process_exit_codes_fail_closed(self):
        args = ["--service", "catalog-service", "--namespace", "lab"]
        with patch("builtins.print"), patch("sre_lab.__main__.read_signal", return_value=1):
            self.assertEqual(main(args), 0)
        with patch("builtins.print"), patch("sre_lab.__main__.read_signal", return_value=0):
            self.assertEqual(main(args), 1)
        for error in (UnknownSignal("missing"), BadStatusLine("malformed HTTP")):
            with patch("builtins.print"), patch("sre_lab.__main__.read_signal", side_effect=error):
                self.assertEqual(main(args), 2)


if __name__ == "__main__":
    unittest.main()
