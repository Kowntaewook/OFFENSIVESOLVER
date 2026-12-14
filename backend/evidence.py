"""Non-sensitive helpers for progress evidence used by timeout policy."""

from __future__ import annotations

import hashlib
import re
import shlex
from collections import deque
from typing import Any

_NO_PROGRESS_MARKERS = (
    "(no output)",
    "no response before timeout",
    "no useful disclosure",
    "no disclosure",
    "remote service closed the connection",
    "format rejected",
    "unknown tool",
    "loop detected",
    "cancelled",
    "error ",
    "error:",
    "[exit ",
    "not found",
    "blocked:",
)
_IGNORED_TOOLS = {"list_files", "notify_coordinator", "tcp_close"}


class EvidenceLedger:
    """Bounded deduplication ledger shared by a challenge swarm."""

    def __init__(self, max_entries: int = 4096) -> None:
        self.max_entries = max(1, int(max_entries))
        self._ids: set[str] = set()
        self._order: deque[str] = deque()

    def add(self, kind: str, stable_id: str) -> bool:
        if not kind or not stable_id:
            return False
        key = f"{kind}:{stable_id}"
        if key in self._ids:
            return False
        if len(self._order) >= self.max_entries:
            self._ids.discard(self._order.popleft())
        self._ids.add(key)
        self._order.append(key)
        return True

    def __len__(self) -> int:
        return len(self._ids)


def evidence_digest(kind: str, value: Any) -> str:
    """Return a stable opaque digest suitable for deduplication."""
    raw = value if isinstance(value, bytes) else str(value).encode("utf-8", errors="replace")
    return hashlib.sha256(kind.encode("utf-8") + b"\0" + raw).hexdigest()


def meaningful_tool_result(tool_name: str, value: Any) -> bool:
    """Reject heartbeats, empty probes and loop errors as timeout evidence."""
    if tool_name.casefold() in _IGNORED_TOOLS:
        return False
    if isinstance(value, tuple):
        return bool(value and value[0])
    text = str(value or "").strip()
    if len(text) < 3:
        return False
    lowered = re.sub(r"\s+", " ", text).casefold()
    return not any(marker in lowered for marker in _NO_PROGRESS_MARKERS)


def material_tool_result(tool_name: str, args: Any, value: Any) -> bool:
    """Apply lightweight argument-aware filtering to a tool result."""
    if not meaningful_tool_result(tool_name, value):
        return False
    data = args if isinstance(args, dict) else {}
    name = tool_name.casefold()
    if name == "write_file":
        return bool(str(data.get("content", "")))
    if name in {"bash", "bash_tool"}:
        command = str(data.get("command", "")).strip().casefold()
        # Environment/timing probes do not establish challenge evidence.
        if re.match(r"^(date|sleep|true|false|echo|printf|pwd|whoami|id|hostname|uname)(?:\s|$)", command):
            return False
        if "/dev/random" in command or "/dev/urandom" in command:
            return False
    return True


def looks_like_workspace_write(command: str) -> bool:
    """Detect a command that may create/update a solver workspace artifact."""
    lowered = str(command or "").casefold()
    if "/challenge/workspace" not in lowered:
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    return any(
        token in {">", ">>", "tee", "cp", "mv", "install", "touch", "dd"}
        or token.endswith((">", ">>"))
        for token in tokens
    )
