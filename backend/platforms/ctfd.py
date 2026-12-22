"""CTFd adapter for the shared platform contract."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar
from urllib.parse import urljoin, urlsplit

import httpx

from backend.ctfd import CTFdClient, normalize_ctfd_url
from backend.platforms.base import PlatformDetection
from backend.platforms.urls import normalize_competition_url


def _is_ctfd_signature(page_text: str) -> bool:
    return bool(
        re.search(r"csrfNonce", page_text, re.IGNORECASE)
        and re.search(r"CTFd", page_text, re.IGNORECASE)
    )


def _redirects_to_login(response: httpx.Response, base_url: str) -> bool:
    if not response.is_redirect:
        return False
    location = response.headers.get("location", "")
    target = urlsplit(urljoin(base_url.rstrip("/") + "/", location))
    base = urlsplit(base_url)
    base_path = base.path.rstrip("/")
    return (
        target.scheme == base.scheme
        and target.netloc == base.netloc
        and target.path.rstrip("/") == f"{base_path}/login"
    )


@dataclass(frozen=True)
class CTFdAdapter:
    platform_id: str = "ctfd"
    display_name: str = "CTFd"
    auth_modes: tuple[str, ...] = ("token", "login", "session")
    capabilities: tuple[str, ...] = ("list", "details", "files", "solves", "submit")
    auth_fields: ClassVar[dict[str, list[dict[str, Any]]]] = {
        "login": [
            {"key": "username", "label": "CTFd 사용자명 또는 팀명", "label_en": "CTFd username or team name", "type": "text", "required": True},
            {"key": "password", "label": "CTFd 비밀번호", "label_en": "CTFd password", "type": "password", "required": True},
        ],
        "token": [
            {"key": "token", "label": "CTFd API 토큰", "label_en": "CTFd API token", "type": "password", "required": True},
        ],
        "session": [
            {"key": "session", "label": "CTFd 브라우저 session 쿠키", "label_en": "CTFd browser session cookie", "type": "password", "required": True},
        ],
    }

    async def detect_url(
        self,
        value: str,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> PlatformDetection | None:
        """Probe only unauthenticated CTFd endpoints; never forwards account data."""
        try:
            entered_url = normalize_competition_url(value)
        except ValueError:
            return None
        if not entered_url:
            return None

        ctfd_base = normalize_ctfd_url(entered_url)
        owns_client = client is None
        probe_client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(5.0),
            follow_redirects=False,
            verify=True,
            headers={"User-Agent": "OFFENSIVESOLVER platform detector"},
        )
        try:
            response = await probe_client.get(f"{ctfd_base}/api/v1/challenges?per_page=1")
            api_signature = False
            if response.status_code < 400:
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
                api_signature = (
                    isinstance(payload, dict)
                    and isinstance(payload.get("success"), bool)
                    and isinstance(payload.get("data"), list)
                )

            page = await probe_client.get(f"{ctfd_base}/challenges")
            page_signature = page.status_code < 400 and _is_ctfd_signature(page.text)
            if not page_signature and (
                _redirects_to_login(response, ctfd_base)
                or _redirects_to_login(page, ctfd_base)
            ):
                # Private or not-yet-started CTFd instances redirect anonymous
                # challenge/API requests to login. Probe that public page
                # without cookies so we can still select the CTFd adapter.
                login = await probe_client.get(f"{ctfd_base}/login")
                page_signature = login.status_code < 400 and _is_ctfd_signature(login.text)
            # Reverse-proxy CTFd installs often expose a /ctfd mount path while
            # customizing the public page branding. Require both the API shape
            # and that explicit mount marker in that case.
            mounted_ctfd = "ctfd" in {part.lower() for part in urlsplit(entered_url).path.split("/")}
            if page_signature or (api_signature and mounted_ctfd):
                return PlatformDetection(
                    self.platform_id,
                    self.display_name,
                    ctfd_base,
                    True,
                    "CTFd 문제 페이지를 확인했습니다. 이제 CTFd 인증 정보를 검증할 수 있습니다.",
                    self.auth_modes,
                    self.capabilities,
                    self.auth_fields,
                    credential_scope=ctfd_base,
                )
        except httpx.HTTPError:
            return None
        finally:
            if owns_client:
                await probe_client.aclose()
        return None

    def create_client(self, base_url: str, auth: dict[str, str]) -> CTFdClient:
        return CTFdClient(
            base_url=base_url,
            token=auth.get("token", ""),
            username=auth.get("username", ""),
            password=auth.get("password", ""),
            session_cookie=auth.get("session", ""),
        )
