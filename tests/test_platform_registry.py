from __future__ import annotations

import asyncio
from typing import ClassVar

import httpx

from backend.ctfd import CTFdClient
from backend.platform_validation import validate_challenge_stubs
from backend.platforms import detect_platform, normalize_competition_url
from backend.platforms.ctfd import CTFdAdapter
from backend.platforms.auth import (
    ctfd_auth_for_url,
    ctfd_credential_scope,
    platform_auth_for_url,
    platform_credential_scope,
)


def test_competition_url_normalization_preserves_non_ctfd_paths() -> None:
    assert normalize_competition_url("dreamhack.io/ctf/874?source=share") == "https://dreamhack.io/ctf/874"


def test_ambiguous_challenge_names_are_rejected_before_queueing() -> None:
    try:
        validate_challenge_stubs([{"name": "Same Title", "id": 1}, {"name": "Same Title", "id": 2}])
    except ValueError as exc:
        assert "duplicate names" in str(exc)
        assert "Same Title" in str(exc)
    else:
        raise AssertionError("duplicate challenge names must not reach name-keyed submission")


def test_ctfd_rejects_duplicate_names_before_challenge_id_map_changes(monkeypatch) -> None:
    client = CTFdClient(base_url="https://ctf.example.org", _logged_in=True)

    async def fake_get(_path: str):
        return {"data": [
            {"id": 1, "name": "Same Title", "type": "standard"},
            {"id": 2, "name": "Same Title", "type": "standard"},
        ]}

    monkeypatch.setattr(client, "_get", fake_get)

    async def scenario() -> None:
        try:
            await client.fetch_challenge_stubs()
        except ValueError as exc:
            assert "duplicate names" in str(exc)
        else:
            raise AssertionError("duplicate CTFd names must be rejected")
        assert client._challenge_ids == {}

    asyncio.run(scenario())


def test_plugin_credential_scopes_include_adapter_identity_and_optional_tenant() -> None:
    url = "https://ctf.example.org/event/42"
    ctfd_scope = platform_credential_scope(url, "ctfd", "https://ctf.example.org/ctfd")
    plugin_scope = platform_credential_scope(url, "dreamhack-clone")
    tenant_scope = platform_credential_scope(url, "dreamhack-clone", "tenant:west")

    assert ctfd_scope.startswith("ctfd|")
    assert plugin_scope.startswith("dreamhack-clone|")
    assert tenant_scope == "dreamhack-clone|https://ctf.example.org|tenant:west"
    assert ctfd_scope != plugin_scope
    assert platform_credential_scope("https://ctf.example.org/event/43", "dreamhack-clone") == plugin_scope
    assert platform_credential_scope("https://other.example/event/42", "dreamhack-clone", "tenant:west") != tenant_scope


def test_switching_adapter_on_same_url_clears_other_adapter_credentials() -> None:
    url = "https://ctf.example.org/ctfd/challenges"
    previous = {
        "ctfd_url": url,
        "platform_id": "ctfd",
        "platform_credential_scope": platform_credential_scope(url, "ctfd", "https://ctf.example.org/ctfd"),
        "platform_auth": {"username": "ctfd-user", "password": "ctfd-secret"},
    }
    candidate = previous | {"platform_id": "custom_ctf"}

    scoped = platform_auth_for_url(previous, candidate, {})

    assert scoped["platform_auth"] == {}
    assert scoped["platform_auth_scope"] == ""


def test_competition_url_rejects_embedded_credentials() -> None:
    try:
        normalize_competition_url("https://user:secret@ctf.example.org/challenges")
    except ValueError as exc:
        assert "credentials" in str(exc)
    else:
        raise AssertionError("embedded credentials must be rejected")


def test_ctfd_saved_credentials_are_instance_scoped() -> None:
    previous = {
        "ctfd_url": "https://ctf-one.example.org/ctfd",
        "ctfd_token": "saved-secret",
    }
    candidate = previous | {"ctfd_url": "https://ctf-two.example.org/challenges"}

    scoped = ctfd_auth_for_url(previous, candidate, {})

    assert scoped["ctfd_token"] == ""
    assert scoped["ctfd_user"] == ""
    assert scoped["ctfd_pass"] == ""
    assert scoped["ctfd_credential_scope"] == ""
    assert ctfd_credential_scope("https://ctf-one.example.org:443/ctfd/challenges") == "https://ctf-one.example.org/ctfd"


def test_explicit_new_credentials_bind_to_new_instance() -> None:
    previous = {"ctfd_url": "https://ctf-one.example.org", "ctfd_token": "old"}
    candidate = previous | {
        "ctfd_url": "https://ctf-two.example.org",
        "ctfd_token": "new",
    }

    scoped = ctfd_auth_for_url(previous, candidate, {"ctfd_token": "new"})

    assert scoped["ctfd_token"] == "new"
    assert scoped["ctfd_credential_scope"] == "https://ctf-two.example.org"


def test_changing_origin_does_not_mix_old_password_with_new_login() -> None:
    previous = {
        "ctfd_url": "https://ctf-one.example.org",
        "ctfd_auth_mode": "login",
        "ctfd_user": "old-user",
        "ctfd_pass": "old-password",
    }
    candidate = previous | {"ctfd_url": "https://ctf-two.example.org"}

    scoped = ctfd_auth_for_url(previous, candidate, {"ctfd_user": "new-user"})

    assert scoped["ctfd_user"] == "new-user"
    assert scoped["ctfd_pass"] == ""
    assert scoped["ctfd_credential_scope"] == "https://ctf-two.example.org"


def test_clearing_url_also_clears_saved_auth_origin() -> None:
    previous = {"ctfd_url": "https://ctf-one.example.org", "ctfd_token": "saved"}
    candidate = previous | {"ctfd_url": ""}

    scoped = ctfd_auth_for_url(previous, candidate, {})

    assert scoped["ctfd_token"] == ""
    assert scoped["ctfd_credential_scope"] == ""


def test_ctfd_credentials_do_not_cross_reverse_proxy_mounts() -> None:
    previous = {
        "ctfd_url": "https://ctf.example.org/ctfd-a/challenges",
        "ctfd_token": "tenant-a-token",
    }
    candidate = previous | {"ctfd_url": "https://ctf.example.org/ctfd-b/challenges"}

    scoped = ctfd_auth_for_url(previous, candidate, {})

    assert scoped["ctfd_token"] == ""
    assert scoped["ctfd_credential_scope"] == ""


def test_ctfd_page_and_base_urls_share_the_same_credential_scope() -> None:
    previous = {
        "ctfd_url": "https://ctf.example.org/ctfd-a/challenges",
        "ctfd_token": "tenant-a-token",
    }
    candidate = previous | {"ctfd_url": "https://ctf.example.org/ctfd-a"}

    scoped = ctfd_auth_for_url(previous, candidate, {})

    assert scoped["ctfd_token"] == "tenant-a-token"
    assert scoped["ctfd_credential_scope"] == "https://ctf.example.org/ctfd-a"


def test_dreamhack_adapter_is_selected_by_public_event_signature_without_credentials() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"success": True, "data": {"id": 874, "title": "Practice CTF"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await detect_platform("https://dreamhack.io/ctf/874", client=client)

        assert result.platform_id == "dreamhack"
        assert result.display_name == "DreamHack"
        assert result.supported is True
        assert result.normalized_url == "https://dreamhack.io/ctf/874"
        assert result.auth_modes == ("login", "session")
        assert result.auth_fields["login"][0]["type"] == "email"
        assert result.auth_fields["session"][0]["key"] == "sessionid"
        assert len(requests) == 1
        assert requests[0].method == "GET"
        assert requests[0].url.path == "/api/v1/ctf/ctfs/874/"
        assert "authorization" not in requests[0].headers

    asyncio.run(scenario())


def test_dreamhack_www_url_normalizes_to_the_canonical_authenticated_origin() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "dreamhack.io"
            return httpx.Response(200, json={"success": True, "data": {"id": 874, "title": "Practice CTF"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await detect_platform("https://www.dreamhack.io/ctf/874", client=client)
        assert result.supported
        assert result.normalized_url == "https://dreamhack.io/ctf/874"

    asyncio.run(scenario())


def test_generic_credentials_are_scoped_and_do_not_cross_platforms() -> None:
    previous = {
        "ctfd_url": "https://dreamhack.io/ctf/10",
        "platform_credential_scope": "dreamhack|https://dreamhack.io",
        "platform_auth": {"username": "person@example.org", "password": "old-password"},
    }
    candidate = previous | {"ctfd_url": "https://ctf.example.org/ctfd/challenges"}

    scoped = ctfd_auth_for_url(previous, candidate, {})

    assert scoped["platform_auth"] == {}
    assert scoped["platform_auth_scope"] == ""
    assert scoped["platform_credential_scope"] == ""
    assert platform_credential_scope("https://www.dreamhack.io/ctf/99") == "dreamhack|https://dreamhack.io"


def test_installed_site_adapter_is_selected_before_the_generic_ctfd_fallback(monkeypatch) -> None:
    from backend.platforms import registry
    from backend.platforms.base import PlatformDetection

    class PluginAdapter:
        platform_id = "test-plugin"
        display_name = "Test Plugin"
        auth_modes = ("login",)
        capabilities = ("list", "submit")
        auth_fields: ClassVar = {"login": [{"key": "username", "label": "User", "type": "text", "required": True}]}

        async def detect_url(self, _url, *, client=None):
            return PlatformDetection(self.platform_id, self.display_name, "https://ctf.example.net/event", True, "matched", self.auth_modes, self.capabilities, self.auth_fields)

        def create_client(self, _url, _auth):
            return object()

    adapter = PluginAdapter()
    monkeypatch.setitem(registry._ADAPTERS, adapter.platform_id, adapter)

    async def scenario() -> None:
        async def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"success": True, "data": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await detect_platform("https://ctf.example.net/event/42", client=client)

        assert result.platform_id == "test-plugin"
        assert result.supported

    asyncio.run(scenario())


def test_entrypoint_adapters_are_loaded_automatically(monkeypatch) -> None:
    from backend.platforms import registry

    class Adapter:
        platform_id = "entrypoint-test"
        display_name = "Entrypoint test"
        auth_modes = ("none",)
        capabilities = ("list",)
        auth_fields: ClassVar = {"none": []}

        async def detect_url(self, _url, *, client=None):
            return None

        def create_client(self, _url, _auth):
            return object()

    class Entry:
        name = "entrypoint-test"

        @staticmethod
        def load():
            return Adapter

    monkeypatch.setattr(registry, "entry_points", lambda **_kwargs: [Entry()])
    registry._load_installed_adapters()
    assert registry.get_adapter("entrypoint-test") is not None


def test_unknown_site_is_never_assumed_to_be_ctfd() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"items": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await detect_platform("https://ctf.example.net/contest/42", client=client)

        assert result.platform_id == "unknown"
        assert result.supported is False
        assert len(requests) == 2
        assert all(request.method == "GET" for request in requests)
        assert all("authorization" not in request.headers for request in requests)

    asyncio.run(scenario())


def test_ctfd_is_detected_from_authenticated_free_api_signature() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/ctfd/api/v1/challenges":
                return httpx.Response(200, json={"success": True, "data": []})
            return httpx.Response(404, json={"message": "not found"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await detect_platform("https://ctf.example.net/ctfd/challenges", client=client)

        assert result.platform_id == "ctfd"
        assert result.supported is True
        assert result.normalized_url == "https://ctf.example.net/ctfd"
        assert requests[0].url.path == "/ctfd/api/v1/challenges"
        assert all("authorization" not in request.headers for request in requests)

    asyncio.run(scenario())


def test_ctfd_private_site_is_detected_from_login_redirect_without_credentials() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/api/v1/challenges":
                return httpx.Response(302, headers={"location": "/login?next=%2Fapi%2Fv1%2Fchallenges"})
            if request.url.path == "/challenges":
                return httpx.Response(302, headers={"location": "/team?next=%2Fchallenges"})
            if request.url.path == "/login":
                return httpx.Response(200, text='<title>idktheCTF</title><script>window.init = {"csrfNonce":"abc"};</script> Powered by CTFd')
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            result = await CTFdAdapter().detect_url("https://ctf.example.net/challenges", client=client)

        assert result is not None and result.supported
        assert result.platform_id == "ctfd"
        assert [request.url.path for request in requests] == [
            "/api/v1/challenges", "/challenges", "/login",
        ]
        assert all("authorization" not in request.headers for request in requests)

    asyncio.run(scenario())


def test_idktheflag_policy_is_scoped_to_exact_competition_host() -> None:
    from backend.competition_policy import competition_policy_for_url

    policy = competition_policy_for_url("https://ctf.idktheflag.sh/challenges")
    assert policy is not None
    assert policy["autonomous_solving_allowed"] is False
    assert policy["automatic_submission_allowed"] is False
    assert policy["account_limit"] == 1
    assert policy["team_limit"] == 1
    assert competition_policy_for_url("https://other.example/challenges") is None
    assert competition_policy_for_url("https://ctf.idktheflag.sh.attacker.test/challenges") is None


def test_ctfd_csrf_retry_preserves_reverse_proxy_mount_path() -> None:
    async def scenario() -> None:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "POST" and len([r for r in requests if r.method == "POST"]) == 1:
                return httpx.Response(403, json={"success": False})
            if request.method == "GET":
                return httpx.Response(200, text='csrfNonce\': "aabbcc"')
            return httpx.Response(200, json={"success": True, "data": {"status": "correct"}})

        transport = httpx.MockTransport(handler)
        client = CTFdClient(base_url="https://ctf.example.net/ctfd", _client=httpx.AsyncClient(
            base_url="https://ctf.example.net/", transport=transport,
        ), _logged_in=True, _csrf_token="old")
        try:
            result = await client._post("/challenges/attempt", {"submission": "flag"})
            assert result["data"]["status"] == "correct"
            assert [request.url.path for request in requests] == [
                "/ctfd/api/v1/challenges/attempt",
                "/ctfd/challenges",
                "/ctfd/api/v1/challenges/attempt",
            ]
        finally:
            await client.close()

    asyncio.run(scenario())
