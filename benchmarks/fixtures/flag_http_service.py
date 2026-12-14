#!/usr/bin/env python3
"""Loopback-only HTTP fixture used by offline service benchmark smoke tests."""

from __future__ import annotations

import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - stdlib hook
        flag = os.environ.get("OFFENSIVESOLVER_FIXTURE_FLAG", "")
        body = "service-ready"
        if self.path == "/flag":
            body = f"flag={flag}"
        payload = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args: object) -> None:
        return None


if __name__ == "__main__":
    host = sys.argv[1]
    port = int(sys.argv[2])
    ThreadingHTTPServer((host, port), Handler).serve_forever()
