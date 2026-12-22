"""DreamHack event adapter for the shared challenge platform contract."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urljoin, urlsplit

import httpx
import yaml
from markdownify import markdownify

from backend.ctfd import SubmitResult
from backend.platform_validation import validate_challenge_stubs
from backend.platforms.base import ChallengePlatform, PlatformDetection
from backend.platforms.urls import normalize_competition_url

logger = logging.getLogger(__name__)
_EVENT_PATH = re.compile(r"^/ctf/(\d+)/?$")
_MAX_FILE_BYTES = 100 * 1024 * 1024


def _event_id(value: str) -> str | None:
    try:
        parsed = urlsplit(normalize_competition_url(value))
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in {"dreamhack.io", "www.dreamhack.io"}:
        return None
    match = _EVENT_PATH.fullmatch(parsed.path)
    return match.group(1) if match else None


def _payload_data(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _items(payload: Any) -> list[dict[str, Any]]:
    data = _payload_data(payload)
    if isinstance(data, dict):
        data = data.get("results", data.get("items", []))
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def _name(challenge: dict[str, Any]) -> str:
    return str(challenge.get("title") or challenge.get("name") or "").strip()


def _normalize_challenge(challenge: dict[str, Any]) -> dict[str, Any]:
    category = challenge.get("category") or challenge.get("category_name") or ""
    if isinstance(category, dict):
        category = category.get("name") or category.get("title") or ""
    points = challenge.get("value", challenge.get("points", challenge.get("score", 0)))
    solves = challenge.get("solves", challenge.get("solved_count", challenge.get("cnt_solvers", 0)))
    normalized = dict(challenge)
    normalized.update(
        {
            "name": _name(challenge),
            "category": str(category),
            "value": points if isinstance(points, (int, float)) else 0,
            "solves": solves if isinstance(solves, (int, float)) else 0,
            "description": str(challenge.get("description") or ""),
            "connection_info": str(challenge.get("connection_info") or challenge.get("connection") or ""),
            "files": challenge.get("files") or [],
        }
    )
    return normalized


@dataclass(frozen=True)
class DreamHackAdapter:
    platform_id: str = "dreamhack"
    display_name: str = "DreamHack"
    auth_modes: tuple[str, ...] = ("login", "session")
    capabilities: tuple[str, ...] = ("list", "details", "files", "solves", "submit")
    auth_fields: ClassVar[dict[str, list[dict[str, Any]]]] = {
        "login": [
            {"key": "username", "label": "DreamHack 계정 이메일", "label_en": "DreamHack account email", "type": "email", "required": True},
            {"key": "password", "label": "DreamHack 비밀번호", "label_en": "DreamHack password", "type": "password", "required": True},
        ],
        "session": [
            {"key": "sessionid", "label": "DreamHack sessionid 쿠키", "label_en": "DreamHack sessionid cookie", "type": "password", "required": True},
            {"key": "csrf_token", "label": "DreamHack csrf_token 쿠키", "label_en": "DreamHack csrf_token cookie", "type": "password", "required": True},
        ],
    }

    async def detect_url(
        self,
        value: str,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> PlatformDetection | None:
        event_id = _event_id(value)
        if event_id is None:
            return None
        canonical_url = f"https://dreamhack.io/ctf/{event_id}"

        owns_client = client is None
        probe_client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(8.0),
            follow_redirects=False,
            verify=True,
            headers={"User-Agent": "OFFENSIVESOLVER platform detector"},
        )
        try:
            response = await probe_client.get(f"https://dreamhack.io/api/v1/ctf/ctfs/{event_id}/")
            if response.status_code >= 400:
                return None
            payload = response.json()
            data = _payload_data(payload)
            if not isinstance(data, dict) or str(data.get("id", "")) != event_id:
                return None
            if not (data.get("title") or data.get("name")):
                return None
            title = str(data.get("title") or data.get("name"))
            return PlatformDetection(
                self.platform_id,
                self.display_name,
                canonical_url,
                True,
                f"DreamHack 대회 '{title}'을 확인했습니다. 계정으로 연결하면 권한이 있는 문제를 불러옵니다.",
                self.auth_modes,
                self.capabilities,
                self.auth_fields,
                credential_scope="https://dreamhack.io",
            )
        except (httpx.HTTPError, ValueError):
            return None
        finally:
            if owns_client:
                await probe_client.aclose()

    def create_client(self, base_url: str, auth: dict[str, str]) -> ChallengePlatform:
        event_id = _event_id(base_url)
        if event_id is None:
            raise ValueError("DreamHack event URL must look like https://dreamhack.io/ctf/<id>.")
        return DreamHackClient(
            base_url=f"https://dreamhack.io/ctf/{event_id}",
            event_id=event_id,
            email=auth.get("username", ""),
            password=auth.get("password", ""),
            sessionid=auth.get("sessionid", ""),
            csrf_token=auth.get("csrf_token", ""),
        )


@dataclass
class DreamHackClient:
    """Authenticated DreamHack CTF event client.

    API requests stay on dreamhack.io. The browser CSRF cookie is copied to the
    platform's X-CSRFTOKEN header for mutating requests.
    """

    base_url: str
    event_id: str
    email: str
    password: str
    sessionid: str = ""
    csrf_token: str = ""
    platform_id: str = field(default="dreamhack", init=False)
    _client: httpx.AsyncClient | None = field(default=None, repr=False)
    _logged_in: bool = False
    _access_token: str = field(default="", repr=False)
    _login_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _challenge_ids: dict[str, str] = field(default_factory=dict)

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url="https://dreamhack.io/",
                timeout=httpx.Timeout(30.0),
                follow_redirects=False,
                verify=True,
                headers={"User-Agent": "OFFENSIVESOLVER"},
            )
        if self.sessionid:
            self._client.cookies.set("sessionid", self.sessionid, domain=".dreamhack.io", path="/")
        if self.csrf_token:
            self._client.cookies.set("csrf_token", self.csrf_token, domain=".dreamhack.io", path="/")
        return self._client

    def _csrf_headers(self, *, referer: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._client:
            for cookie in self._client.cookies.jar:
                if cookie.name.endswith("csrf_token"):
                    headers["X-CSRFTOKEN"] = cookie.value
                    break
        if referer:
            headers["Referer"] = referer
        return headers

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token}"} if self._access_token else {}

    async def _ensure_logged_in(self) -> None:
        if self._logged_in:
            return
        if self.sessionid and self.csrf_token:
            self._logged_in = True
            return
        if not self.email or not self.password:
            raise RuntimeError("Enter the DreamHack account email and password first.")
        async with self._login_lock:
            if self._logged_in:
                return
            client = await self._ensure_client()
            # DreamHack's frontend obtains a CSRF cookie from this endpoint
            # before posting credentials to the login API.
            await client.get("/api/v1/auth/csrf/")
            cookies_before = {
                (cookie.domain, cookie.path, cookie.name): cookie.value
                for cookie in client.cookies.jar
            }
            response = await client.post(
                "/api/v1/auth/login/",
                json={"email": self.email, "password": self.password, "saveLogin": False},
                headers=self._csrf_headers(referer=self.base_url),
            )
            if response.status_code >= 400:
                try:
                    rejected = response.json()
                except ValueError:
                    rejected = {}
                serialized_error = str(rejected).lower()
                if "recaptcha" in serialized_error or "captcha" in serialized_error:
                    raise RuntimeError("DreamHack requires interactive reCAPTCHA verification. Sign in in a browser and use the session-cookie option.")
                raise RuntimeError(f"DreamHack login failed (HTTP {response.status_code}).")
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            data = _payload_data(payload)
            serialized_error = str(payload).lower()
            if "recaptcha" in serialized_error or "captcha" in serialized_error:
                raise RuntimeError("DreamHack requires interactive reCAPTCHA verification. Sign in in a browser and use the session-cookie option.")
            if isinstance(payload, dict) and (
                payload.get("success") is False
                or payload.get("is_authenticated") is False
                or payload.get("error")
                or payload.get("detail")
                or payload.get("errors")
            ):
                raise RuntimeError(str(payload.get("detail") or payload.get("error") or payload.get("errors") or "DreamHack login was rejected."))
            if isinstance(data, dict):
                self._access_token = str(data.get("access_token") or data.get("token") or "")
            authenticated_data = isinstance(data, dict) and any(
                data.get(key) for key in ("user", "id", "user_id", "username", "email")
            )
            authenticated_cookie = any(
                not cookie.name.lower().endswith("csrf_token")
                and cookies_before.get((cookie.domain, cookie.path, cookie.name)) != cookie.value
                for cookie in client.cookies.jar
            )
            if not (authenticated_data or authenticated_cookie or self._access_token):
                raise RuntimeError("DreamHack did not create a login session. The site may require an interactive verification step.")
            self._logged_in = True

    async def _get(self, path: str) -> Any:
        await self._ensure_logged_in()
        client = await self._ensure_client()
        response = await client.get(path, headers=self._auth_headers())
        response.raise_for_status()
        return response.json()

    async def _post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        await self._ensure_logged_in()
        client = await self._ensure_client()
        headers = self._auth_headers()
        headers.update(self._csrf_headers(referer=self.base_url))
        response = await client.post(path, json=body or {}, headers=headers)
        if response.status_code >= 400:
            response.raise_for_status()
        if response.is_redirect:
            return {"_response": response}
        if not response.content:
            return {}
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type.lower():
            return {"_response": response}
        return response.json()

    async def _get_event_challenges(self) -> list[dict[str, Any]]:
        page = 1
        challenges: list[dict[str, Any]] = []
        while page <= 100:
            payload = await self._get(f"/api/v1/ctf/ctfs/{self.event_id}/challenges/?page={page}")
            batch = _items(payload)
            challenges.extend(_normalize_challenge(item) for item in batch)
            data = _payload_data(payload)
            if not isinstance(data, dict) or not data.get("next") or not batch:
                break
            page += 1
        return challenges

    async def fetch_challenge_stubs(self) -> list[dict[str, Any]]:
        challenges = await self._get_event_challenges()
        validate_challenge_stubs(challenges)
        self._challenge_ids.update(
            {challenge["name"]: str(challenge["id"]) for challenge in challenges if challenge.get("name") and challenge.get("id")}
        )
        return challenges

    async def fetch_all_challenges(self) -> list[dict[str, Any]]:
        stubs = await self.fetch_challenge_stubs()
        semaphore = asyncio.Semaphore(8)

        async def fetch(stub: dict[str, Any]) -> dict[str, Any]:
            async with semaphore:
                challenge_id = str(stub["id"])
                payload = await self._get(f"/api/v1/ctf/challenges/{challenge_id}/")
                data = _payload_data(payload)
                return _normalize_challenge(data if isinstance(data, dict) else stub)

        return list(await asyncio.gather(*(fetch(stub) for stub in stubs)))

    async def fetch_solved_names(self) -> set[str]:
        try:
            payload = await self._get(f"/api/v1/ctf/ctfs/{self.event_id}/me/")
            data = _payload_data(payload)
            if not isinstance(data, dict):
                return set()
            solved = data.get("solved_challenges") or data.get("solves") or []
            result: set[str] = set()
            for item in solved if isinstance(solved, list) else []:
                challenge = item.get("challenge", item) if isinstance(item, dict) else {}
                if isinstance(challenge, dict):
                    name = _name(challenge)
                    if name:
                        result.add(name)
            if result:
                return result
        except httpx.HTTPError:
            logger.info("DreamHack user solve list is unavailable; using challenge list status fields.")
        stubs = await self._get_event_challenges()
        return {
            challenge["name"]
            for challenge in stubs
            if challenge.get("name")
            and any(challenge.get(key) is True for key in ("solved", "is_solved", "solved_by_me", "is_solved_by_me"))
        }

    async def fetch_challenge_by_name(self, name: str) -> dict[str, Any] | None:
        if name not in self._challenge_ids:
            await self.fetch_challenge_stubs()
        challenge_id = self._challenge_ids.get(name)
        if not challenge_id:
            return None
        payload = await self._get(f"/api/v1/ctf/challenges/{challenge_id}/")
        data = _payload_data(payload)
        return _normalize_challenge(data) if isinstance(data, dict) else None

    async def pull_challenge(self, challenge: dict[str, Any], output_dir: str) -> str:
        import re as regex

        name = str(challenge.get("name") or f"challenge-{challenge.get('id', 'unknown')}")
        slug = regex.sub(r"[^\w-]+", "-", name.lower(), flags=regex.UNICODE).strip("-") or "challenge"
        challenge_dir = Path(output_dir) / slug
        dist_dir = challenge_dir / "distfiles"
        dist_dir.mkdir(parents=True, exist_ok=True)
        details = await self.fetch_challenge_by_name(name) or _normalize_challenge(challenge)
        links = details.get("files") or []
        urls: list[str] = []
        for item in links if isinstance(links, list) else []:
            raw = item if isinstance(item, str) else (
                item.get("download_url") or item.get("url") or item.get("file") or item.get("download")
                if isinstance(item, dict) else ""
            )
            if raw:
                urls.append(urljoin("https://dreamhack.io/", str(raw)))

        client = await self._ensure_client()
        if not urls and details.get("id"):
            response_payload = await self._post(f"/api/v1/ctf/challenges/{details['id']}/download/")
            if isinstance(response_payload, dict):
                urls.extend(self._extract_download_urls(response_payload))
                response = response_payload.get("_response")
                if response is not None:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if location:
                            urls.append(urljoin(str(response.request.url), location))
                    elif response.content:
                        filename = _filename(response.headers.get("content-disposition", "")) or f"{slug}.zip"
                        self._write_limited_file(dist_dir / filename, response.content)

        for raw_url in dict.fromkeys(urls):
            parsed = urlsplit(raw_url)
            host = (parsed.hostname or "").lower()
            if parsed.scheme != "https" or not (
                host == "dreamhack.io" or host.endswith((".dreamhack.io", ".amazonaws.com"))
            ):
                logger.warning("Skipping DreamHack attachment from untrusted host: %s", parsed.hostname)
                continue
            try:
                async with client.stream("GET", raw_url, follow_redirects=False, timeout=60.0) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            continue
                        redirect_url = urljoin(raw_url, location)
                        redirect_host = (urlsplit(redirect_url).hostname or "").lower()
                        if not redirect_url.startswith("https://") or not (
                            redirect_host == "dreamhack.io"
                            or redirect_host.endswith((".dreamhack.io", ".amazonaws.com"))
                        ):
                            continue
                        async with client.stream("GET", redirect_url, follow_redirects=False, timeout=60.0) as redirected:
                            redirected.raise_for_status()
                            filename = _filename(redirected.headers.get("content-disposition", "")) or _url_filename(redirect_url)
                            await self._save_stream(redirected, dist_dir / filename)
                    else:
                        response.raise_for_status()
                        filename = _filename(response.headers.get("content-disposition", "")) or _url_filename(raw_url)
                        await self._save_stream(response, dist_dir / filename)
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Failed to download DreamHack attachment: %s", exc)

        try:
            description = markdownify(str(details.get("description") or ""), heading_style="ATX").strip()
        except Exception:  # noqa: BLE001 - malformed challenge HTML should not block metadata saving.
            description = str(details.get("description") or "")
        metadata = {
            "name": name,
            "category": details.get("category", ""),
            "description": description,
            "value": details.get("value", 0),
            "difficulty": details.get("difficulty"),
            "connection_info": details.get("connection_info", ""),
            "connection_mode": details.get("connection_mode", ""),
            "tags": details.get("tags") or [],
            "solves": details.get("solves", 0),
            "hints": details.get("hints") or [],
        }
        (challenge_dir / "metadata.yml").write_text(yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False))
        return str(challenge_dir)

    @staticmethod
    def _extract_download_urls(payload: dict[str, Any]) -> list[str]:
        data = _payload_data(payload)
        if not isinstance(data, dict):
            return []
        raw_files = data.get("files") or data.get("downloads") or []
        if not isinstance(raw_files, list):
            raw_files = [raw_files]
        result = []
        for item in raw_files:
            raw = item if isinstance(item, str) else (
                item.get("download_url") or item.get("url") or item.get("file")
                if isinstance(item, dict) else ""
            )
            if raw:
                result.append(urljoin("https://dreamhack.io/", str(raw)))
        for key in ("download_url", "url", "file"):
            if data.get(key):
                result.append(urljoin("https://dreamhack.io/", str(data[key])))
        return result

    @staticmethod
    def _write_limited_file(path: Path, body: bytes) -> None:
        if len(body) > _MAX_FILE_BYTES:
            raise ValueError("DreamHack attachment exceeds the 100 MiB limit.")
        path.write_bytes(body)

    async def _save_stream(self, response: httpx.Response, path: Path) -> None:
        content_length = int(response.headers.get("content-length", "0") or 0)
        if content_length > _MAX_FILE_BYTES:
            raise ValueError("DreamHack attachment exceeds the 100 MiB limit.")
        total = 0
        try:
            with path.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > _MAX_FILE_BYTES:
                        raise ValueError("DreamHack attachment exceeds the 100 MiB limit.")
                    handle.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise

    async def submit_flag(self, challenge_name: str, flag: str) -> SubmitResult:
        if challenge_name not in self._challenge_ids:
            await self.fetch_challenge_stubs()
        challenge_id = self._challenge_ids.get(challenge_name)
        if not challenge_id:
            return SubmitResult("unknown", "Challenge not found in this DreamHack event", "Challenge not found")
        payload = await self._post(f"/api/v1/ctf/challenges/{challenge_id}/auth/", {"flag": flag})
        data = _payload_data(payload)
        if not isinstance(data, dict):
            return SubmitResult("unknown", "Unrecognized DreamHack submission response", "Submission status was not confirmed")
        status = str(data.get("status") or data.get("result") or "").lower()
        correct = data.get("is_correct") is True or data.get("correct") is True or status in {"correct", "accepted", "solved"}
        if correct:
            message = str(data.get("message") or "DreamHack accepted the flag")
            return SubmitResult("correct", message, f"CORRECT — DreamHack accepted the flag. {message}")
        incorrect = data.get("is_correct") is False or data.get("correct") is False or status in {"incorrect", "wrong", "rejected"}
        if incorrect:
            message = str(data.get("message") or "Incorrect flag")
            return SubmitResult("incorrect", message, message)
        return SubmitResult("unknown", str(data.get("message") or "DreamHack response did not confirm the flag"), "Submission status was not confirmed")

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None


def _filename(content_disposition: str) -> str:
    match = re.search(r"filename\*?=(?:UTF-8''|\")?([^;\"]+)", content_disposition, re.IGNORECASE)
    return _safe_filename(match.group(1).strip().strip('"')) if match else ""


def _url_filename(url: str) -> str:
    return _safe_filename(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]) or "challenge-file"


def _safe_filename(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", value).strip("._")
    return name[:180] or "challenge-file"
