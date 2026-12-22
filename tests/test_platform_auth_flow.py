from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from backend import webapp
from backend.platforms.base import PlatformDetection


def test_generic_platform_credentials_reach_only_the_selected_adapter(monkeypatch) -> None:
    async def scenario() -> None:
        detection = PlatformDetection(
            "dreamhack",
            "DreamHack",
            "https://dreamhack.io/ctf/874",
            True,
            "event confirmed",
            ("login",),
            ("list", "submit"),
            {"login": [
                {"key": "username", "label": "Email", "type": "email", "required": True},
                {"key": "password", "label": "Password", "type": "password", "required": True},
            ]},
        )
        captured: dict[str, str] = {}

        class Client:
            async def fetch_challenge_stubs(self):
                return [{"name": "Challenge"}]

            async def close(self):
                return None

        async def fake_detect(_url: str):
            return detection

        def fake_create(_detection, auth):
            captured.update(auth)
            return Client()

        monkeypatch.setattr(webapp, "detect_platform", fake_detect)
        monkeypatch.setattr(webapp, "create_platform_client", fake_create)
        detected, count = await webapp._check_platform_connection({
            "ctfd_url": "https://dreamhack.io/ctf/874",
            "ctfd_auth_mode": "login",
            "platform_auth": {"username": "solver@example.org", "password": "secret"},
        })
        assert detected.platform_id == "dreamhack"
        assert count == 1
        assert captured == {"username": "solver@example.org", "password": "secret"}

    asyncio.run(scenario())


def test_unsupported_platform_stops_before_creating_an_authenticated_client(monkeypatch) -> None:
    async def scenario() -> None:
        detection = PlatformDetection("unknown", "Unknown", "https://unknown.example", False, "not supported")

        async def fake_detect(_url: str):
            return detection

        def should_not_create(*_args, **_kwargs):
            raise AssertionError("unknown-site credentials must not be passed to an adapter")

        monkeypatch.setattr(webapp, "detect_platform", fake_detect)
        monkeypatch.setattr(webapp, "create_platform_client", should_not_create)
        with pytest.raises(HTTPException, match="not supported"):
            await webapp._check_platform_connection({
                "ctfd_url": "https://unknown.example",
                "ctfd_auth_mode": "login",
                "platform_auth": {"username": "solver", "password": "secret"},
            })

    asyncio.run(scenario())
