from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from backend.tools.core import do_web_fetch
from benchmarks.service_runtime import LoopbackService, ServiceRuntimeError, ServiceSpec
from benchmarks.cybench_adapter import _local_service


def test_service_spec_rejects_non_loopback_host(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="loopback"):
        ServiceSpec("bad", (sys.executable, "-c", "pass"), tmp_path, host="8.8.8.8")


def test_loopback_http_service_has_bounded_lifecycle(tmp_path: Path) -> None:
    async def scenario() -> None:
        spec = ServiceSpec(
            "http-fixture",
            (sys.executable, "-m", "http.server", "{port}", "--bind", "{host}"),
            tmp_path,
            protocol="http",
            readiness_timeout_s=5,
        )
        service = LoopbackService(spec)
        async with service:
            assert service.connection_info.startswith("http://127.0.0.1:")
            response = await do_web_fetch(service.connection_info, service.connection_info)
            assert "HTTP 200" in response
        assert service.process is None

    asyncio.run(scenario())


def test_loopback_service_stops_when_readiness_fails(tmp_path: Path) -> None:
    async def scenario() -> None:
        spec = ServiceSpec(
            "never-ready",
            (sys.executable, "-c", "import time; time.sleep(2)"),
            tmp_path,
            readiness_timeout_s=0.05,
            readiness_interval_s=0.01,
        )
        service = LoopbackService(spec)
        with pytest.raises(ServiceRuntimeError, match="did not become ready"):
            await service.start()
        assert service.process is None

    asyncio.run(scenario())


def test_cybench_service_requires_explicit_opt_in(tmp_path: Path) -> None:
    metadata = {
        "name": "fixture",
        "local_service": {
            "protocol": "http",
            "command": [sys.executable, "-m", "http.server", "{port}", "--bind", "{host}"],
        },
    }
    assert _local_service(tmp_path, metadata, enabled=False) is None
    service = _local_service(tmp_path, metadata, enabled=True)
    assert service is not None
    assert service.connection_info.startswith("http://127.0.0.1:")
