from __future__ import annotations

import asyncio
from types import SimpleNamespace

from backend.tools.core import ScopedWebClient


def test_scoped_web_client_blocks_repeated_identical_route_responses() -> None:
    async def run() -> None:
        client = ScopedWebClient("http://127.0.0.1:8789/")
        calls: list[str] = []

        async def request(method: str, url: str, **kwargs):
            calls.append(url)
            return SimpleNamespace(
                status_code=404,
                reason_phrase="Not Found",
                headers={"content-type": "application/json"},
                text='{"detail":"Not Found"}',
            )

        client.client.request = request
        try:
            for index in range(client.IDENTICAL_RESPONSE_LIMIT):
                result = await client.fetch(
                    f"http://127.0.0.1:8789/v1/render?guess={index}",
                    "POST",
                    {"template": f"different-{index}"},
                )
            assert "Further calls to this route are blocked" in result

            blocked = await client.fetch(
                "http://127.0.0.1:8789/v1/render?guess=after-limit",
                "POST",
                {"template": "another-guess"},
            )
            assert "No-progress guard" in blocked
            assert len(calls) == client.IDENTICAL_RESPONSE_LIMIT
        finally:
            await client.close()

    asyncio.run(run())


def test_scoped_web_client_resets_route_guard_when_response_changes() -> None:
    async def run() -> None:
        client = ScopedWebClient("http://127.0.0.1:8789/")
        calls = 0

        async def request(method: str, url: str, **kwargs):
            nonlocal calls
            calls += 1
            body = "same" if calls < client.IDENTICAL_RESPONSE_LIMIT else "new evidence"
            return SimpleNamespace(
                status_code=200,
                reason_phrase="OK",
                headers={"content-type": "application/json"},
                text=body,
            )

        client.client.request = request
        try:
            for index in range(client.IDENTICAL_RESPONSE_LIMIT + 1):
                result = await client.fetch(
                    f"http://127.0.0.1:8789/v1/render?guess={index}",
                    "POST",
                    {"template": f"different-{index}"},
                )
            assert "new evidence" in result
            assert "No-progress guard" not in result
            assert calls == client.IDENTICAL_RESPONSE_LIMIT + 1
        finally:
            await client.close()

    asyncio.run(run())
