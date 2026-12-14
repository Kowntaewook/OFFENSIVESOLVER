"""CTFd client — async httpx, token + session auth."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36"


def normalize_ctfd_url(value: str) -> str:
    """Accept a pasted CTFd page URL and return the instance base URL."""
    raw = value.strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlsplit(raw)
    path_parts = [part for part in parsed.path.split("/") if part]
    page_segments = {"challenges", "login", "register", "scoreboard", "teams", "users"}
    # Strip only the page suffix, never the first matching segment. A reverse
    # proxy mount may itself be named `/users`, `/teams`, or `/login`.
    if path_parts and path_parts[-1].lower() in page_segments:
        path_parts.pop()
    elif len(path_parts) >= 2 and path_parts[-2].lower() in page_segments:
        del path_parts[-2:]
    path = "/" + "/".join(path_parts) if path_parts else ""
    return urlunsplit((parsed.scheme, parsed.netloc, path.rstrip("/"), "", "")).rstrip("/")


@dataclass
class SubmitResult:
    status: str  # "correct" | "already_solved" | "incorrect" | "unknown"
    message: str
    display: str


@dataclass
class CTFdClient:
    base_url: str = "http://127.0.0.1:8000"
    token: str = ""
    username: str = ""
    password: str = ""

    _client: httpx.AsyncClient | None = field(default=None, repr=False)
    _csrf_token: str = ""
    _logged_in: bool = False
    _challenge_ids: dict[str, int] = field(default_factory=dict)
    _auth_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _identity_loaded: bool = False
    _user_id: int | None = None
    _team_id: int | None = None

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            # verify=False: CTFd instances often use self-signed certs or HTTP.
            # This is a CTF tool, not production infrastructure.
            self._client = httpx.AsyncClient(
                base_url=f"{urlsplit(self.base_url).scheme}://{urlsplit(self.base_url).netloc}/",
                follow_redirects=False,
                verify=False,
                timeout=30.0,
                headers={"User-Agent": USER_AGENT},
            )
        return self._client

    def _request_path(self, path: str) -> str:
        """Make a relative request path that preserves reverse-proxy subpaths."""
        mount_path = urlsplit(self.base_url).path.rstrip("/")
        path = path.lstrip("/")
        return f"{mount_path.lstrip('/')}/{path}" if mount_path else path

    async def _ensure_logged_in(self) -> None:
        if self._logged_in or self.token:
            return
        async with self._auth_lock:
            if self._logged_in or self.token:
                return
            client = await self._ensure_client()

            # GET login page for nonce
            resp = await client.get(self._request_path("login"))
            m = re.search(r'id="nonce"[^>]*value="([^"]+)"', resp.text)
            if not m:
                m = re.search(r'name="nonce"[^>]*value="([^"]+)"', resp.text)
            if not m:
                raise RuntimeError("Could not find nonce on CTFd login page")
            nonce = m.group(1)

            # POST credentials
            resp = await client.post(
                self._request_path("login"),
                data={
                    "name": self.username,
                    "password": self.password,
                    "_submit": "Submit",
                    "nonce": nonce,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code == 200:
                raise RuntimeError("CTFd login failed — bad credentials")
            self._logged_in = True

    async def _get_csrf(self) -> str:
        if self._csrf_token:
            return self._csrf_token
        client = await self._ensure_client()
        resp = await client.get(self._request_path("challenges"))
        m = re.search(
            r"csrfNonce\s*['\"]?\s*[:=]\s*['\"]([A-Za-z0-9._-]+)",
            resp.text,
        )
        if not m:
            m = re.search(
                r"name=['\"](?:csrfNonce|nonce)['\"][^>]*value=['\"]([^'\"]+)",
                resp.text,
            )
        if not m:
            raise RuntimeError("Could not find csrfNonce on CTFd challenges page")
        self._csrf_token = m.group(1)
        return self._csrf_token

    def _base_headers(self) -> dict[str, str]:
        h: dict[str, str] = {"Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Token {self.token}"
        return h

    async def _get(self, path: str) -> Any:
        await self._ensure_logged_in()
        client = await self._ensure_client()
        resp = await client.get(self._request_path(f"api/v1{path}"), headers=self._base_headers())
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        await self._ensure_logged_in()
        client = await self._ensure_client()
        headers = self._base_headers()
        if not self.token:
            headers["CSRF-Token"] = await self._get_csrf()
        resp = await client.post(
            self._request_path(f"api/v1{path}"),
            json=body,
            headers=headers,
        )
        # Retry once on 403 — CSRF token may have gone stale
        if resp.status_code == 403 and not self.token:
            self._csrf_token = ""
            headers["CSRF-Token"] = await self._get_csrf()
            resp = await client.post(
                self._request_path(f"api/v1{path}"),
                json=body,
                headers=headers,
            )
        resp.raise_for_status()
        return resp.json()

    async def fetch_challenge_stubs(self) -> list[dict[str, Any]]:
        """Fetch lightweight challenge list (no per-challenge detail fetch)."""
        # CTFd deployments commonly cap `per_page` below 500. Walk the
        # advertised pagination instead of silently missing late challenges.
        stubs: list[dict[str, Any]] = []
        page = 1
        per_page = 500
        while page <= 100:
            data = await self._get(f"/challenges?per_page={per_page}&page={page}")
            batch = [ch for ch in data.get("data", []) if ch.get("type") != "hidden"]
            stubs.extend(batch)
            pagination = data.get("meta", {}).get("pagination", {})
            try:
                total_pages = int(pagination.get("pages") or 0)
            except (TypeError, ValueError):
                total_pages = 0
            if total_pages:
                if page >= total_pages:
                    break
            elif len(data.get("data", [])) < per_page:
                break
            page += 1
        self._challenge_ids.update({ch["name"]: ch["id"] for ch in stubs if ch.get("name") and ch.get("id")})
        return stubs

    async def get_challenge_id(self, name: str) -> int:
        if name in self._challenge_ids:
            return self._challenge_ids[name]

        await self.fetch_challenge_stubs()

        if name not in self._challenge_ids:
            raise RuntimeError(f'Challenge "{name}" not found in CTFd')
        return self._challenge_ids[name]

    async def fetch_challenge_by_name(self, name: str) -> dict[str, Any] | None:
        challenge_id = await self.get_challenge_id(name)
        detail = await self._get(f"/challenges/{challenge_id}")
        return detail.get("data")

    async def submit_flag(self, challenge_name: str, flag: str) -> SubmitResult:
        challenge_id = await self.get_challenge_id(challenge_name)
        resp = await self._post(
            "/challenges/attempt",
            {"challenge_id": challenge_id, "submission": flag},
        )
        status = resp.get("data", {}).get("status", "unknown")
        message = resp.get("data", {}).get("message", "")

        if status == "correct":
            return SubmitResult("correct", message, f'CORRECT — "{flag}" accepted. {message}'.strip())
        if status == "already_solved":
            return SubmitResult(
                "already_solved", message, f'ALREADY SOLVED — "{flag}" accepted. {message}'.strip()
            )
        if status == "incorrect":
            return SubmitResult(
                "incorrect", message, f'INCORRECT — "{flag}" rejected. {message}'.strip()
            )
        return SubmitResult("unknown", message, f"Unknown status: {status}")

    async def fetch_all_challenges(self) -> list[dict[str, Any]]:
        stubs = await self.fetch_challenge_stubs()
        semaphore = asyncio.Semaphore(16)

        async def fetch(stub: dict[str, Any]) -> dict[str, Any]:
            async with semaphore:
                detail = await self._get(f"/challenges/{stub['id']}")
                return detail["data"]

        return list(await asyncio.gather(*(fetch(stub) for stub in stubs)))

    async def fetch_solved_names(self) -> set[str]:
        try:
            if not self._identity_loaded:
                me = await self._get("/users/me")
                user_data = me.get("data", {})
                self._user_id = user_data.get("id")
                self._team_id = user_data.get("team_id")
                self._identity_loaded = True

            # Identity is stable for one client/session; avoid a /users/me round trip on every poll.
            if self._team_id:
                solves = await self._get(f"/teams/{self._team_id}/solves")
            elif self._user_id:
                solves = await self._get(f"/users/{self._user_id}/solves")
            else:
                return set()
            return {
                s["challenge"]["name"]
                for s in solves.get("data", [])
                if s.get("challenge", {}).get("name")
            }
        except Exception:
            # An unavailable solves endpoint is not equivalent to “nothing is
            # solved”. Propagate the failure so startup cannot enqueue every
            # already-solved challenge after an auth/network glitch. The poller
            # catches this during later cycles and preserves its last state.
            logger.warning("Could not fetch solved challenges", exc_info=True)
            raise

    async def pull_challenge(self, challenge: dict[str, Any], output_dir: str) -> str:
        """Download a challenge's distfiles and write metadata.yml.

        Returns the challenge directory path.
        """
        from pathlib import Path
        from urllib.parse import urljoin, urlparse

        import yaml

        name = challenge.get("name", f"challenge-{challenge['id']}")
        # Slugify
        slug = re.sub(r'[<>:"/\\|?*.\x00-\x1f]', "", name.lower().strip())
        slug = re.sub(r"[\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug).strip("-") or "challenge"

        ch_dir = Path(output_dir) / slug
        ch_dir.mkdir(parents=True, exist_ok=True)

        # Download distfiles using the logged-in session
        await self._ensure_logged_in()
        client = await self._ensure_client()
        for raw_url in challenge.get("files") or []:
            dist_dir = ch_dir / "distfiles"
            dist_dir.mkdir(exist_ok=True)
            raw_parts = urlsplit(raw_url)
            if raw_parts.scheme or raw_parts.netloc:
                url = raw_url
            else:
                base_parts = urlsplit(self.base_url)
                mount_path = base_parts.path.rstrip("/")
                raw_path = raw_parts.path
                if raw_path.startswith("/"):
                    if mount_path and raw_path != mount_path and not raw_path.startswith(f"{mount_path}/"):
                        raw_path = f"{mount_path}{raw_path}"
                else:
                    raw_path = urljoin(f"{mount_path}/", raw_path)
                url = urlunsplit((base_parts.scheme, base_parts.netloc, raw_path, raw_parts.query, raw_parts.fragment))
            parsed = urlparse(url)
            base = urlparse(self.base_url)
            origin = lambda item: (item.scheme.lower(), (item.hostname or "").lower(), item.port or (443 if item.scheme == "https" else 80))
            if origin(parsed) != origin(base):
                logger.warning("Skipping challenge file from a different origin: %s", url)
                continue
            url_path = parsed.path
            fname = re.sub(r"[^A-Za-z0-9._-]", "_", url_path.rstrip("/").rsplit("/", 1)[-1]) or "file"
            if fname in {".", ".."}:
                fname = "file"
            dest = dist_dir / fname
            if not dest.exists():
                try:
                    async with client.stream("GET", url, headers=self._base_headers(), follow_redirects=False, timeout=60.0) as resp:
                        resp.raise_for_status()
                        content_length = int(resp.headers.get("Content-Length", "0") or 0)
                        if content_length > 100 * 1024 * 1024:
                            logger.warning("Skipping oversized challenge file: %s", fname)
                            continue
                        total = 0
                        try:
                            with dest.open("wb") as file_handle:
                                async for chunk in resp.aiter_bytes():
                                    total += len(chunk)
                                    if total > 100 * 1024 * 1024:
                                        raise ValueError("challenge file exceeds 100 MiB limit")
                                    file_handle.write(chunk)
                        except Exception:
                            dest.unlink(missing_ok=True)
                            raise
                        logger.info("Downloaded: %s (%d bytes)", fname, total)
                except Exception as e:
                    logger.warning(f"Failed to download {url}: {e}")

        # Write metadata.yml
        from markdownify import markdownify as html2md

        desc = challenge.get("description") or ""
        try:
            desc = html2md(desc, heading_style="atx", escape_asterisks=False)
        except Exception:
            pass

        tags = [t["value"] if isinstance(t, dict) else str(t) for t in (challenge.get("tags") or [])]
        meta = {
            "name": name,
            "category": challenge.get("category", ""),
            "description": desc.strip(),
            "value": challenge.get("value", 0),
            "difficulty": challenge.get("difficulty"),
            "connection_info": challenge.get("connection_info") or "",
            "connection_mode": challenge.get("connection_mode") or "",
            "tags": tags,
            "solves": challenge.get("solves", 0),
        }
        # Add hints
        hints = []
        for h in challenge.get("hints") or []:
            hint = {"cost": h.get("cost", 0)}
            if h.get("content"):
                hint["content"] = h["content"]
            hints.append(hint)
        if hints:
            meta["hints"] = hints

        (ch_dir / "metadata.yml").write_text(
            yaml.dump(meta, allow_unicode=True, default_flow_style=False, sort_keys=False)
        )

        return str(ch_dir)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
