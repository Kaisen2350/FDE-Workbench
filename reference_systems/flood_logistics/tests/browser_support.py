"""A real server in its own process, for tests that need to kill it or reach it with a browser."""

import contextlib
import http.client
import os
import random
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import List

APP = Path(__file__).resolve().parents[1]


def free_port() -> int:
    # Random, so test classes that run at the same time do not end up on each other's server.
    for port in random.sample(range(10_000, 30_000), 50):
        with contextlib.closing(socket.socket()) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free port between 8201 and 8299")


class ServerProcess:
    """`python -m flood_logistics serve` on a fixed port, so it can stop and come back at the same address."""

    def __init__(self, database: str):
        self.database, self.port, self.process = database, free_port(), None
        self.url = f"http://localhost:{self.port}"

    def start(self) -> "ServerProcess":
        self.process = subprocess.Popen(
            [sys.executable, "-W", "ignore", "-m", "flood_logistics", "--database", self.database, "serve",
             "--port", str(self.port), "--local-demo"],
            cwd=APP, env={**os.environ, "PYTHONPATH": str(APP)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            if self.process.poll() is not None:
                raise RuntimeError(f"the server exited with code {self.process.returncode}")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health", timeout=2).read()
                return self
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        self.kill()
        raise RuntimeError("the server did not start")

    def kill(self) -> None:
        """SIGKILL: no chance to finish or tidy up."""
        if self.process and self.process.poll() is None:
            self.process.kill()
        if self.process:
            self.process.wait()
        self.process = None


class LossyLink:
    """Stands between the browser and the server. While `losing`, the server does the work but no answer to a sync comes back.

    It works outside the browser because Safari's engine does not let a test intercept what a service worker handles.
    """

    def __init__(self, server: ServerProcess):
        self.losing = False
        self.lost: List[int] = []
        link = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def relay(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.close_connection = True
                upstream = http.client.HTTPConnection("127.0.0.1", server.port, timeout=20)
                try:
                    upstream.request(self.command, self.path, body or None, dict(self.headers.items()))
                    answer = upstream.getresponse()
                    content = answer.read()
                except OSError:
                    return  # the server is down: the browser sees a closed connection
                finally:
                    upstream.close()
                if link.losing and self.path == "/api/sync":
                    link.lost.append(answer.status)
                    return
                self.send_response(answer.status)
                for name, value in answer.getheaders():
                    if name.lower() not in ("connection", "content-length", "transfer-encoding", "date", "server"):
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Connection", "close")
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(content)

            do_GET = do_POST = relay

            def log_message(self, *_: object) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://localhost:{self.http.server_port}"
        Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()
