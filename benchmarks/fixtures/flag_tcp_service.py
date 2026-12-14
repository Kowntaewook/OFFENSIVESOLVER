#!/usr/bin/env python3
"""Loopback-only TCP fixture used by offline service benchmark smoke tests."""

from __future__ import annotations

import os
import socketserver
import sys


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        flag = os.environ.get("OFFENSIVESOLVER_FIXTURE_FLAG", "")
        self.wfile.write(b"fixture-ready\n")
        command = self.rfile.readline(256).strip().lower()
        if command in {b"flag", b"get flag"}:
            self.wfile.write(f"{flag}\n".encode())
        else:
            self.wfile.write(b"try: flag\n")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    host = sys.argv[1]
    port = int(sys.argv[2])
    with Server((host, port), Handler) as server:
        server.serve_forever()
