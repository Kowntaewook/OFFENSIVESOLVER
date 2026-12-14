"""Challenge-scoped tool policy shared by solver backends.

The model should not have to choose between stateful and stateless network
primitives when the challenge metadata already tells us which one is safe.
Keeping this policy in one small module prevents the Codex and Pydantic
backends from drifting apart.
"""

from __future__ import annotations

import re


COMMON_TOOL_NAMES = {
    "bash",
    "read_file",
    "write_file",
    "list_files",
    "archive_inspect",
    "submit_flag",
    "notify_coordinator",
}


def has_tcp_endpoint(connection_info: str) -> bool:
    return bool(re.search(r"\b(?:nc|ncat|netcat)\b", connection_info or "", re.IGNORECASE))


def has_web_endpoint(connection_info: str) -> bool:
    return bool(re.search(r"https?://", connection_info or "", re.IGNORECASE))


def is_interactive_tcp(
    category: str,
    connection_info: str,
    connection_mode: str = "",
    description: str = "",
) -> bool:
    """Return whether metadata explicitly establishes a persistent session."""
    mode = (connection_mode or "").strip().lower()
    if mode in {"interactive", "stateful", "persistent"}:
        return True
    if mode in {"stateless", "oneshot", "one-shot"}:
        return False

    # Backward-compatible inference for existing metadata. Unknown services
    # keep both tool families; only explicit staged-session wording hides the
    # stateless primitive.
    evidence = f"{category} {description}".lower()
    if not has_tcp_endpoint(connection_info):
        return False
    return any(token in evidence for token in (
        "persistent session",
        "persistent tcp",
        "same connection",
        "staged session",
        "staged",
        "multi-stage",
        "interactive session",
    ))
    cat = (category or "").lower()
    return has_tcp_endpoint(connection_info) and any(
        token in cat for token in ("pwn", "exploit", "binary")
    )


def allowed_tool_names(
    category: str,
    connection_info: str,
    *,
    connection_mode: str = "",
    description: str = "",
    use_vision: bool = False,
    include_check_findings: bool = False,
) -> set[str]:
    """Return the smallest useful tool bundle for a challenge."""
    names = set(COMMON_TOOL_NAMES)
    if include_check_findings:
        names.add("check_findings")
    if has_web_endpoint(connection_info):
        names.add("web_fetch")
    if has_tcp_endpoint(connection_info):
        if is_interactive_tcp(category, connection_info, connection_mode, description):
            names.update({"tcp_open", "tcp_send", "tcp_recv", "tcp_close"})
        else:
            names.update({"tcp_exchange", "tcp_batch_exchange"})
    if use_vision:
        names.add("view_image")
    return names

