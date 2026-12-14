from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from backend.ctfd import CTFdClient, normalize_ctfd_url


def test_ctfd_url_normalization_preserves_mount_segments() -> None:
    assert normalize_ctfd_url("https://ctf.example/ctfd/challenges") == "https://ctf.example/ctfd"
    assert normalize_ctfd_url("https://ctf.example/users/ctfd/challenges") == "https://ctf.example/users/ctfd"
    assert normalize_ctfd_url("https://ctf.example/ctfd/challenges/42") == "https://ctf.example/ctfd"


def test_ctfd_challenge_listing_walks_pagination(monkeypatch) -> None:
    client = CTFdClient(base_url="https://ctf.example/ctfd")
    pages = {
        1: {"data": [{"id": 1, "name": "first", "type": "standard"}], "meta": {"pagination": {"pages": 2}}},
        2: {"data": [{"id": 2, "name": "second", "type": "standard"}, {"id": 3, "name": "hidden", "type": "hidden"}], "meta": {"pagination": {"pages": 2}}},
    }

    async def fake_get(path: str):
        page = int(path.rsplit("page=", 1)[1])
        return pages[page]

    monkeypatch.setattr(client, "_get", fake_get)

    async def scenario() -> None:
        stubs = await client.fetch_challenge_stubs()
        assert [item["name"] for item in stubs] == ["first", "second"]
        assert client._challenge_ids == {"first": 1, "second": 2}

    asyncio.run(scenario())


def test_ctfd_csrf_retry_preserves_reverse_proxy_mount(monkeypatch) -> None:
    client = CTFdClient(base_url="https://ctf.example/ctfd")
    calls: list[str] = []

    class FakeHttpClient:
        async def post(self, path: str, **_kwargs):
            calls.append(path)
            if len(calls) == 1:
                return SimpleNamespace(status_code=403)
            return SimpleNamespace(status_code=200, json=lambda: {"data": {"status": "correct"}})

    original_post = FakeHttpClient.post

    async def post_with_status(self, path: str, **kwargs):
        response = await original_post(self, path, **kwargs)
        response.raise_for_status = lambda: None
        return response

    FakeHttpClient.post = post_with_status

    async def ensure_client():
        return FakeHttpClient()

    async def ensure_logged_in():
        return None

    async def get_csrf():
        return "abc123"

    monkeypatch.setattr(client, "_ensure_client", ensure_client)
    monkeypatch.setattr(client, "_ensure_logged_in", ensure_logged_in)
    monkeypatch.setattr(client, "_get_csrf", get_csrf)

    async def scenario() -> None:
        data = await client._post("/challenges/attempt", {"challenge_id": 1, "submission": "FLAG{x}"})
        assert data["data"]["status"] == "correct"
        assert calls == ["ctfd/api/v1/challenges/attempt", "ctfd/api/v1/challenges/attempt"]

    asyncio.run(scenario())


def test_ctfd_solved_fetch_failure_is_not_treated_as_empty(monkeypatch) -> None:
    client = CTFdClient(base_url="https://ctf.example/ctfd", token="token")

    async def fail_get(_path: str):
        raise RuntimeError("temporary CTFd outage")

    monkeypatch.setattr(client, "_get", fail_get)

    async def scenario() -> None:
        with pytest.raises(RuntimeError, match="temporary CTFd outage"):
            await client.fetch_solved_names()

    asyncio.run(scenario())
