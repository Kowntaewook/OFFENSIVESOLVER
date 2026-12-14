"""Shared dependency types — avoids circular imports between agents and tools."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from backend.cost_tracker import CostTracker
from backend.ctfd import CTFdClient
from backend.admission import ExtensionAdmission
from backend.sandbox import DockerSandbox

if TYPE_CHECKING:
    from backend.message_bus import ChallengeMessageBus

# Type for the deduped submit callback: (flag) -> (display, is_confirmed)
SubmitFn = Callable[[str], Coroutine[Any, Any, tuple[str, bool]]]
EvidenceFn = Callable[[str, str], None]


@dataclass
class SolverDeps:
    sandbox: DockerSandbox
    ctfd: CTFdClient
    challenge_dir: str
    challenge_name: str
    workspace_dir: str
    use_vision: bool
    challenge_meta: Any = None
    web_session: Any = None
    tcp_session: Any = None
    cost_tracker: CostTracker | None = None
    confirmed_flag: str | None = None
    message_bus: ChallengeMessageBus | None = None
    model_spec: str = ""
    submit_fn: SubmitFn | None = None  # Deduped flag submission via swarm
    no_submit: bool = False
    cancel_event: asyncio.Event | None = None
    notify_coordinator: Callable[[str], Coroutine[Any, Any, None]] | None = None
    # Novel, substantive evidence only; tool activity and heartbeats do not
    # use this callback for timeout extension.
    record_evidence: EvidenceFn | None = None


@dataclass
class CoordinatorDeps:
    ctfd: CTFdClient
    cost_tracker: CostTracker
    settings: Any
    model_specs: list[str] = field(default_factory=list)
    challenges_root: str = "challenges"
    no_submit: bool = False
    max_concurrent_challenges: int = 10
    long_lane_limit: int = 2
    extension_admission: ExtensionAdmission | None = None
    spawn_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    spawn_reservations: set[str] = field(default_factory=set, repr=False)
    long_lane_active: set[str] = field(default_factory=set, repr=False)

    msg_port: int = 0  # 0 = auto-pick free port

    # Runtime state
    coordinator_inbox: asyncio.Queue = field(default_factory=asyncio.Queue)
    operator_inbox: asyncio.Queue = field(default_factory=asyncio.Queue)
    swarms: dict[str, Any] = field(default_factory=dict)
    swarm_tasks: dict[str, asyncio.Task] = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)
    # Evidence kept after a swarm finishes so a user can generate a writeup
    # on demand without keeping the solver swarm alive.
    writeup_sources: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    challenge_dirs: dict[str, str] = field(default_factory=dict)
    challenge_metas: dict[str, Any] = field(default_factory=dict)
