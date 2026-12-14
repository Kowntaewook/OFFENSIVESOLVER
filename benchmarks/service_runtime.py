"""Bounded loopback service lifecycle for offline CTF fixtures.

Only an explicit argv list is started. The service endpoint is loopback-only,
and readiness/termination are bounded so a fixture cannot leak into a live
target or leave a child process behind.
"""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Mapping


class ServiceRuntimeError(RuntimeError):
    """Raised when a local benchmark service cannot start or become ready."""


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@dataclass(frozen=True)
class ServiceSpec:
    """Explicit local service command and bounded readiness contract."""

    name: str
    command: tuple[str, ...]
    cwd: Path
    protocol: Literal["tcp", "http"] = "tcp"
    host: str = "127.0.0.1"
    port: int = 0
    path: str = "/"
    readiness_timeout_s: float = 15.0
    readiness_interval_s: float = 0.1
    env: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.host not in {"127.0.0.1", "localhost"}:
            raise ValueError("benchmark services must bind to loopback")
        if not self.command or any(not str(part) for part in self.command):
            raise ValueError("service command must be a non-empty argv list")
        command_text = " ".join(str(part) for part in self.command)
        if "0.0.0.0" in command_text or "[::]" in command_text:
            raise ValueError("service command declares a wildcard bind")
        if "{host}" not in command_text and not any(
            token in command_text for token in ("127.0.0.1", "localhost")
        ):
            raise ValueError("service command must declare a loopback bind")
        if not 0 <= self.port <= 65535:
            raise ValueError("service port must be between 0 and 65535")
        if self.readiness_timeout_s <= 0 or self.readiness_interval_s <= 0:
            raise ValueError("service readiness bounds must be positive")
        if not self.path.startswith("/"):
            raise ValueError("HTTP readiness path must start with '/'")


class LoopbackService:
    """Start, probe, and reap one explicitly configured local service."""

    def __init__(self, spec: ServiceSpec) -> None:
        self.spec = spec
        self.port = spec.port or _free_loopback_port()
        self.process: asyncio.subprocess.Process | None = None
        self.started_at: float | None = None

    @property
    def host(self) -> str:
        return "127.0.0.1"

    @property
    def connection_info(self) -> str:
        if self.spec.protocol == "http":
            return f"http://{self.host}:{self.port}{self.spec.path}"
        return f"nc {self.host} {self.port}"

    def _argv(self) -> list[str]:
        return [
            str(part).replace("{host}", self.host).replace("{port}", str(self.port))
            for part in self.spec.command
        ]

    def _environment(self) -> dict[str, str]:
        # Do not inherit API keys, ChatGPT tokens, or the operator's full env.
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.spec.cwd),
            "LANG": "C.UTF-8",
            "OFFENSIVESOLVER_SERVICE_HOST": self.host,
            "OFFENSIVESOLVER_SERVICE_PORT": str(self.port),
        }
        env.update({str(k): str(v) for k, v in self.spec.env.items()})
        return env

    async def start(self) -> "LoopbackService":
        if self.process is not None:
            raise ServiceRuntimeError(f"service {self.spec.name!r} is already running")
        if not self.spec.cwd.is_dir():
            raise ServiceRuntimeError(f"service cwd does not exist: {self.spec.cwd}")
        try:
            self.process = await asyncio.create_subprocess_exec(
                *self._argv(), cwd=str(self.spec.cwd), env=self._environment(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
        except (OSError, ValueError) as exc:
            raise ServiceRuntimeError(f"could not start service {self.spec.name!r}: {exc}") from exc
        self.started_at = time.monotonic()
        try:
            await self.wait_ready()
        except BaseException:
            await self.stop()
            raise
        return self

    async def _probe(self) -> bool:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), timeout=1.0
            )
            if self.spec.protocol == "http":
                request = (
                    f"GET {self.spec.path} HTTP/1.0\r\n"
                    f"Host: {self.host}\r\nConnection: close\r\n\r\n"
                )
                writer.write(request.encode("ascii"))
                await writer.drain()
                response = await asyncio.wait_for(reader.read(128), timeout=1.0)
                ready = response.startswith(b"HTTP/")
            else:
                ready = True
            writer.close()
            await writer.wait_closed()
            return ready
        except (OSError, asyncio.TimeoutError, ConnectionError):
            return False

    async def wait_ready(self) -> None:
        deadline = time.monotonic() + self.spec.readiness_timeout_s
        while time.monotonic() < deadline:
            if self.process is None:
                raise ServiceRuntimeError("service process disappeared before readiness")
            if self.process.returncode is not None:
                raise ServiceRuntimeError(
                    f"service {self.spec.name!r} exited before readiness (code {self.process.returncode})"
                )
            if await self._probe():
                return
            await asyncio.sleep(self.spec.readiness_interval_s)
        raise ServiceRuntimeError(f"service {self.spec.name!r} did not become ready in time")

    async def stop(self) -> None:
        process = self.process
        self.process = None
        if process is None:
            return
        if process.returncode is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except (OSError, ProcessLookupError):
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
            try:
                await asyncio.wait_for(process.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                await process.wait()
        else:
            await process.wait()

    async def __aenter__(self) -> "LoopbackService":
        return await self.start()

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop()
