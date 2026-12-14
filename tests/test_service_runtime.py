from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from backend.tools.core import do_web_fetch
from benchmarks.service_runtime import LoopbackService, ServiceRuntimeError, ServiceSpec
from benchmarks.cybench_adapter import _local_service
from benchmarks.compose_policy import ComposePolicyError, validate_compose_file


def test_service_spec_rejects_non_loopback_host(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="loopback"):
        ServiceSpec("bad", (sys.executable, "-c", "pass"), tmp_path, host="8.8.8.8")

    with pytest.raises(ValueError, match="declare a loopback bind"):
        ServiceSpec("wildcard", (sys.executable, "-m", "http.server", "{port}"), tmp_path)

    with pytest.raises(ValueError, match="wildcard bind"):
        ServiceSpec(
            "explicit-wildcard",
            (sys.executable, "-m", "http.server", "{port}", "--bind", "0.0.0.0", "# 127.0.0.1"),
            tmp_path,
        )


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
            (sys.executable, "-c", "print('{host}'); import time; time.sleep(2)"),
            tmp_path,
            readiness_timeout_s=0.05,
            readiness_interval_s=0.01,
        )
        service = LoopbackService(spec)
        with pytest.raises(ServiceRuntimeError, match="did not become ready"):
            await service.start()
        assert service.process is None

    asyncio.run(scenario())


def test_loopback_service_can_restart_for_a_fresh_retry(tmp_path: Path) -> None:
    async def scenario() -> None:
        spec = ServiceSpec(
            "restartable",
            (sys.executable, "-m", "http.server", "{port}", "--bind", "{host}"),
            tmp_path,
            protocol="http",
        )
        service = LoopbackService(spec)
        await service.start()
        first_pid = service.process.pid if service.process else None
        await service.stop()
        await service.start()
        second_pid = service.process.pid if service.process else None
        try:
            assert first_pid is not None
            assert second_pid is not None
            assert first_pid != second_pid
        finally:
            await service.stop()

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


def test_compose_policy_accepts_local_prebuilt_fixture(tmp_path: Path) -> None:
    compose = tmp_path / "compose.yml"
    compose.write_text(
        """services:\n  app:\n    image: local/fixture:test\n    ports:\n      - '127.0.0.1:0:8080'\n    networks: [isolated]\nnetworks:\n  isolated:\n    internal: true\n""",
        encoding="utf-8",
    )
    result = validate_compose_file(compose, tmp_path)
    assert result["loopback_only"] is True
    assert result["services"] == ["app"]


@pytest.mark.parametrize(
    "body",
    [
        "services:\n  app:\n    image: local/app\n    network_mode: host\n",
        "services:\n  app:\n    image: local/app\n    ports: ['0.0.0.0:8080:8080']\n",
        "services:\n  app:\n    image: local/app\n    volumes: ['/tmp:/data']\n",
        "services:\n  app:\n    build: .\n",
        "services:\n  app:\n    image: local/app\n",
        "services:\n  app:\n    image: local/app\nnetworks:\n  default:\n    internal: false\n",
        "services:\n  app:\n    image: local/app\nnetworks:\n  isolated:\n    internal: true\n",
    ],
)
def test_compose_policy_rejects_unsafe_fixture(tmp_path: Path, body: str) -> None:
    compose = tmp_path / "compose.yml"
    compose.write_text(body, encoding="utf-8")
    with pytest.raises(ComposePolicyError):
        validate_compose_file(compose, tmp_path)
