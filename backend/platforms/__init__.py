"""Competition platform detection and adapter contracts."""

from backend.platforms.base import ChallengePlatform, PlatformAdapter, PlatformDetection
from backend.platforms.registry import (
    create_platform_client,
    detect_platform,
    get_adapter,
    normalize_competition_url,
    register_adapter,
)

__all__ = [
    "ChallengePlatform",
    "PlatformAdapter",
    "PlatformDetection",
    "create_platform_client",
    "detect_platform",
    "get_adapter",
    "normalize_competition_url",
    "register_adapter",
]
