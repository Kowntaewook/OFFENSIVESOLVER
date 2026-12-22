"""Shared contracts for platform clients and URL detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ChallengePlatform(Protocol):
    """The operations the solver needs from a competition platform adapter."""

    platform_id: str
    base_url: str

    async def fetch_challenge_stubs(self) -> list[dict[str, Any]]: ...
    async def fetch_all_challenges(self) -> list[dict[str, Any]]: ...
    async def fetch_solved_names(self) -> set[str]: ...
    async def fetch_challenge_by_name(self, name: str) -> dict[str, Any] | None: ...
    async def pull_challenge(self, challenge: dict[str, Any], output_dir: str) -> str: ...
    async def submit_flag(self, challenge_name: str, flag: str) -> Any: ...
    async def close(self) -> None: ...


class PlatformAdapter(Protocol):
    """One platform implementation, selected by the platform registry."""

    platform_id: str
    display_name: str
    auth_modes: tuple[str, ...]
    capabilities: tuple[str, ...]
    auth_fields: dict[str, list[dict[str, Any]]]

    async def detect_url(self, value: str, *, client: Any = None) -> PlatformDetection | None: ...
    def create_client(self, base_url: str, auth: dict[str, str]) -> ChallengePlatform: ...


@dataclass(frozen=True)
class PlatformDetection:
    """Safe pre-auth result for a pasted competition URL."""

    platform_id: str
    display_name: str
    normalized_url: str
    supported: bool
    reason: str
    auth_modes: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    auth_fields: dict[str, list[dict[str, Any]]] | None = None
    # Adapter-selected account/tenant boundary; not a credential value.
    credential_scope: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "platform_id": self.platform_id,
            "display_name": self.display_name,
            "normalized_url": self.normalized_url,
            "supported": self.supported,
            "reason": self.reason,
            "auth_modes": list(self.auth_modes),
            "capabilities": list(self.capabilities),
            "auth_fields": self.auth_fields or {},
        }
