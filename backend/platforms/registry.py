"""URL-first platform selection. Detection never sends account credentials."""

from __future__ import annotations

import logging
from importlib.metadata import entry_points
from urllib.parse import urlsplit

import httpx

from backend.platforms.base import ChallengePlatform, PlatformAdapter, PlatformDetection
from backend.platforms.ctfd import CTFdAdapter
from backend.platforms.dreamhack import DreamHackAdapter
from backend.platforms.urls import normalize_competition_url

logger = logging.getLogger(__name__)
_KNOWN_NON_CTFD_HOSTS = {
    "dreamhack.io": ("dreamhack", "DreamHack"),
}
_ADAPTERS: dict[str, PlatformAdapter] = {
    "dreamhack": DreamHackAdapter(),
    "ctfd": CTFdAdapter(),
}


def _load_installed_adapters() -> None:
    """Load trusted adapters installed as package entry points."""
    try:
        candidates = entry_points(group="offensivesolver.platforms")
    except TypeError:  # pragma: no cover - compatibility with older Python
        candidates = entry_points().select(group="offensivesolver.platforms")
    for entry in candidates:
        try:
            loaded = entry.load()
            adapter = loaded() if callable(loaded) else loaded
            register_adapter(adapter)
        except ValueError as exc:
            logger.debug("Skipping duplicate platform adapter %s: %s", entry.name, exc)
        except Exception:
            logger.exception("Could not load platform adapter entry point %s", entry.name)


def register_adapter(adapter: PlatformAdapter) -> None:
    """Register a platform implementation; URL matching remains adapter-owned."""
    if not adapter.platform_id or adapter.platform_id in _ADAPTERS:
        raise ValueError(f"Platform adapter is already registered: {adapter.platform_id!r}")
    _ADAPTERS[adapter.platform_id] = adapter


def get_adapter(platform_id: str) -> PlatformAdapter | None:
    return _ADAPTERS.get(platform_id)


_load_installed_adapters()


def _known_platform(hostname: str) -> tuple[str, str] | None:
    host = hostname.lower().rstrip(".")
    for registered_host, identity in _KNOWN_NON_CTFD_HOSTS.items():
        if host == registered_host or host.endswith(f".{registered_host}"):
            return identity
    return None


async def detect_platform(
    value: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> PlatformDetection:
    """Find an installed adapter using host rules and safe unauthenticated probes."""
    try:
        entered_url = normalize_competition_url(value)
    except ValueError as exc:
        return PlatformDetection("invalid", "잘못된 주소", "", False, str(exc))
    if not entered_url:
        return PlatformDetection("unknown", "알 수 없는 플랫폼", "", False, "대회 주소를 입력해 주세요.")

    known = _known_platform(urlsplit(entered_url).hostname or "")
    if known:
        platform_id, display_name = known
        adapter = _ADAPTERS.get(platform_id)
        if adapter:
            try:
                matched = await adapter.detect_url(entered_url, client=client)
            except Exception as exc:
                logger.exception("Platform adapter %s failed URL detection", platform_id)
                return PlatformDetection(platform_id, display_name, entered_url, False, f"{display_name} adapter check failed: {exc}")
            if matched and matched.supported:
                return matched
            reason = matched.reason if matched else f"{display_name} 어댑터가 이 주소 형식을 지원하지 않습니다. 인증 정보는 전송하지 않았습니다."
            return PlatformDetection(platform_id, display_name, entered_url, False, reason)
        return PlatformDetection(
            platform_id,
            display_name,
            entered_url,
            False,
            f"{display_name} 사이트를 감지했지만 연결 어댑터는 아직 없습니다. 인증 정보는 전송하지 않았습니다.",
        )

    owns_client = client is None
    probe_client = client or httpx.AsyncClient(
        timeout=httpx.Timeout(5.0),
        follow_redirects=False,
        verify=True,
        headers={"User-Agent": "OFFENSIVESOLVER platform detector"},
    )
    try:
        adapters = [adapter for key, adapter in _ADAPTERS.items() if key != "ctfd"]
        if "ctfd" in _ADAPTERS:
            adapters.append(_ADAPTERS["ctfd"])
        for adapter in adapters:
            try:
                detection = await adapter.detect_url(entered_url, client=probe_client)
            except Exception:
                logger.exception("Platform adapter %s failed URL detection", adapter.platform_id)
                continue
            if detection and detection.supported:
                return detection
    finally:
        if owns_client:
            await probe_client.aclose()

    return PlatformDetection(
        "unknown",
        "알 수 없는 플랫폼",
        entered_url,
        False,
        "등록된 어댑터가 이 사이트를 인식하지 못했습니다. 플랫폼 어댑터를 추가하기 전까지 인증 정보는 전송되지 않습니다.",
    )


def create_platform_client(detection: PlatformDetection, auth: dict[str, str]) -> ChallengePlatform:
    if not detection.supported:
        raise ValueError(detection.reason)
    adapter = get_adapter(detection.platform_id)
    if adapter is None:
        raise ValueError(f"No adapter is installed for {detection.display_name}.")
    return adapter.create_client(detection.normalized_url, auth)
