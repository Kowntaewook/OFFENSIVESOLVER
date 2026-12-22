from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from backend.platforms.dreamhack import DreamHackAdapter, DreamHackClient


def test_dreamhack_adapter_lists_details_tracks_solves_submits_and_downloads(tmp_path: Path) -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "GET" and request.url.path == "/api/v1/auth/csrf/":
                return httpx.Response(
                    204,
                    headers={"set-cookie": "app.csrf_token=csrf-123; Domain=dreamhack.io; Path=/"},
                )
            if request.method == "POST" and request.url.path == "/api/v1/auth/login/":
                assert request.headers["x-csrftoken"] == "csrf-123"
                assert request.read().decode() == '{"email":"solver@example.org","password":"secret","saveLogin":false}'
                return httpx.Response(
                    200,
                    json={"success": True, "data": {"user": {"email": "solver@example.org"}}},
                    headers={"set-cookie": "app_session=logged-in; Domain=dreamhack.io; Path=/"},
                )
            if request.method == "GET" and request.url.path == "/api/v1/ctf/ctfs/874/challenges/":
                return httpx.Response(200, json={"success": True, "data": [{
                    "id": 11, "title": "Reverse Challenge", "category": {"name": "Reverse"}, "points": 300, "solves": 2,
                }]})
            if request.method == "GET" and request.url.path == "/api/v1/ctf/challenges/11/":
                return httpx.Response(200, json={"success": True, "data": {
                    "id": 11, "title": "Reverse Challenge", "category": "Reverse", "points": 300,
                    "description": "<p>Analyze the supplied binary.</p>", "files": [], "hints": ["Inspect strings"],
                }})
            if request.method == "GET" and request.url.path == "/api/v1/ctf/ctfs/874/me/":
                return httpx.Response(200, json={"success": True, "data": {"solved_challenges": [{"title": "Reverse Challenge"}]}})
            if request.method == "POST" and request.url.path == "/api/v1/ctf/challenges/11/auth/":
                assert request.headers["x-csrftoken"] == "csrf-123"
                return httpx.Response(200, json={"success": True, "data": {"status": "correct", "message": "accepted"}})
            if request.method == "POST" and request.url.path == "/api/v1/ctf/challenges/11/download/":
                return httpx.Response(302, headers={"location": "https://files.amazonaws.com/reverse.zip"})
            if request.method == "GET" and request.url.host == "files.amazonaws.com":
                return httpx.Response(200, content=b"PK\x03\x04mock-archive", headers={"content-length": "16"})
            return httpx.Response(404, json={"error": f"unexpected route {request.method} {request.url}"})

        http_client = httpx.AsyncClient(
            base_url="https://dreamhack.io/",
            transport=httpx.MockTransport(handler),
            follow_redirects=False,
        )
        client = DreamHackAdapter().create_client(
            "https://www.dreamhack.io/ctf/874",
            {"username": "solver@example.org", "password": "secret"},
        )
        assert isinstance(client, DreamHackClient)
        client._client = http_client
        try:
            stubs = await client.fetch_challenge_stubs()
            assert stubs[0]["name"] == "Reverse Challenge"
            assert stubs[0]["category"] == "Reverse"
            assert stubs[0]["value"] == 300

            details = await client.fetch_all_challenges()
            assert details[0]["description"] == "<p>Analyze the supplied binary.</p>"
            assert await client.fetch_solved_names() == {"Reverse Challenge"}

            result = await client.submit_flag("Reverse Challenge", "DH{verified}")
            assert result.status == "correct"

            challenge_dir = Path(await client.pull_challenge(details[0], str(tmp_path)))
            assert (challenge_dir / "distfiles" / "reverse.zip").read_bytes() == b"PK\x03\x04mock-archive"
            metadata = (challenge_dir / "metadata.yml").read_text()
            assert "Analyze the supplied binary." in metadata

            auth_requests = [request for request in requests if request.url.host == "dreamhack.io" and request.url.path != "/ctf/874"]
            assert all("authorization" not in request.headers for request in auth_requests)
            assert any(request.url.host == "files.amazonaws.com" for request in requests)
        finally:
            await client.close()

    asyncio.run(scenario())


def test_dreamhack_login_does_not_treat_anonymous_csrf_cookie_as_authenticated() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path == "/api/v1/auth/csrf/":
                return httpx.Response(
                    204,
                    headers={"set-cookie": "app.csrf_token=csrf-only; Domain=dreamhack.io; Path=/"},
                )
            if request.method == "POST" and request.url.path == "/api/v1/auth/login/":
                return httpx.Response(200, json={"success": True})
            return httpx.Response(401, json={"error": "not authenticated"})

        http_client = httpx.AsyncClient(base_url="https://dreamhack.io/", transport=httpx.MockTransport(handler))
        client = DreamHackClient(
            base_url="https://dreamhack.io/ctf/874",
            event_id="874",
            email="solver@example.org",
            password="wrong",
            _client=http_client,
        )
        try:
            with pytest.raises(RuntimeError, match="did not create a login session"):
                await client.fetch_challenge_stubs()
        finally:
            await client.close()

    asyncio.run(scenario())


def test_dreamhack_login_token_is_sent_on_later_api_requests() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "GET" and request.url.path == "/api/v1/auth/csrf/":
                return httpx.Response(204, headers={"set-cookie": "csrf_token=csrf; Domain=dreamhack.io; Path=/"})
            if request.method == "POST" and request.url.path == "/api/v1/auth/login/":
                return httpx.Response(200, json={"success": True, "data": {"access_token": "access-123"}})
            if request.method == "GET" and request.url.path == "/api/v1/ctf/ctfs/874/challenges/":
                assert request.headers["authorization"] == "Bearer access-123"
                return httpx.Response(200, json={"success": True, "data": []})
            return httpx.Response(404)

        http_client = httpx.AsyncClient(base_url="https://dreamhack.io/", transport=httpx.MockTransport(handler))
        client = DreamHackClient(
            base_url="https://dreamhack.io/ctf/874",
            event_id="874",
            email="solver@example.org",
            password="secret",
            _client=http_client,
        )
        try:
            assert await client.fetch_challenge_stubs() == []
            assert client._logged_in
            assert client._access_token == "access-123"
            assert any(request.headers.get("authorization") == "Bearer access-123" for request in requests)
        finally:
            await client.close()

    asyncio.run(scenario())


def test_dreamhack_session_cookie_mode_skips_password_login() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/api/v1/ctf/ctfs/874/challenges/":
                assert "sessionid=session-value" in request.headers["cookie"]
                assert "csrf_token=csrf-value" in request.headers["cookie"]
                return httpx.Response(200, json={"success": True, "data": []})
            return httpx.Response(404)

        http_client = httpx.AsyncClient(base_url="https://dreamhack.io/", transport=httpx.MockTransport(handler))
        client = DreamHackAdapter().create_client(
            "https://dreamhack.io/ctf/874",
            {"sessionid": "session-value", "csrf_token": "csrf-value"},
        )
        assert isinstance(client, DreamHackClient)
        client._client = http_client
        try:
            assert await client.fetch_challenge_stubs() == []
            assert len(requests) == 1
            assert requests[0].method == "GET"
        finally:
            await client.close()

    asyncio.run(scenario())
