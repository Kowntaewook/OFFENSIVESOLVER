"""Competition-specific participation restrictions."""

from __future__ import annotations

from urllib.parse import urlsplit


IDKTHEFLAG_HOST = "ctf.idktheflag.sh"


def competition_policy_for_url(value: str) -> dict[str, object] | None:
    """Return the known event policy for an exact competition host."""
    try:
        parsed = urlsplit(value.strip())
        hostname = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    if hostname != IDKTHEFLAG_HOST:
        return None
    return {
        "id": "idktheflag",
        "display_name": "idktheCTF",
        "autonomous_solving_allowed": False,
        "automatic_submission_allowed": False,
        "account_limit": 1,
        "team_limit": 1,
        "reason": "대회 규칙에 완전 자동 풀이 금지가 있어 이 대회에서는 에이전트 자동 풀이를 사용할 수 없습니다.",
    }
