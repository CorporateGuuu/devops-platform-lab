"""Explicit synthetic Prometheus instant-vector fixture for the SRE reader."""
from http.server import BaseHTTPRequestHandler
import json
from time import time
from urllib.parse import urlsplit, parse_qs

from sre_lab.__main__ import METRIC, query_url
from .rollout import serve

SERVICE = "catalog-service"
NAMESPACE = "progressive-lab"


def prometheus_fixture(signal):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            # Only the exact scoped query used by the existing SRE reader is accepted.
            expected = urlsplit(query_url("http://127.0.0.1:1", SERVICE, NAMESPACE))
            parsed = urlsplit(self.path)
            if parsed.path != expected.path or parse_qs(parsed.query) != parse_qs(expected.query):
                self.send_error(400)
                return
            gate = signal()
            result = [] if gate is None else [{
                "metric": {"__name__": METRIC, "service": SERVICE, "namespace": NAMESPACE},
                "value": [time(), str(gate)]
            }]
            payload = json.dumps({"status": "success", "data": {"resultType": "vector", "result": result}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return serve(Handler)
