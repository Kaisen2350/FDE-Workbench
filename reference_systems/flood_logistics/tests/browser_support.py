"""A real server in its own process, for tests that need to kill it or reach it with a browser."""

import contextlib
import os
import random
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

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
