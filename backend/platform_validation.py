"""Shared validation for challenge lists consumed by name-keyed orchestration."""

from __future__ import annotations

from collections import Counter
from typing import Any


def validate_challenge_stubs(stubs: list[dict[str, Any]]) -> None:
    """Refuse ambiguous names before adapters mutate lookup state or queue work."""
    names = [str(challenge.get("name") or "").strip() for challenge in stubs]
    missing = sum(not name for name in names)
    duplicates = sorted(name for name, count in Counter(name for name in names if name).items() if count > 1)
    if missing or duplicates:
        details = []
        if missing:
            details.append(f"{missing} challenge(s) have no name")
        if duplicates:
            details.append("duplicate names: " + ", ".join(repr(name) for name in duplicates[:8]))
        raise ValueError(
            "The platform returned ambiguous challenge names ("
            + "; ".join(details)
            + "). OFFENSIVESOLVER currently addresses challenges by name, so it stopped to avoid queuing or submitting to the wrong challenge."
        )
