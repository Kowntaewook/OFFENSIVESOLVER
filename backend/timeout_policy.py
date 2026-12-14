"""Difficulty-aware wall-clock budgets for challenge swarms.

The solver still keeps tool-level limits (for example, a bounded TCP read),
but the challenge as a whole gets an adaptive budget.  A long budget is earned
by observable progress and is shared by all models, including a safety
fallback; it is not multiplied per model.
"""

from __future__ import annotations

import asyncio
import inspect
import math
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any


OBSERVATION_CHECKPOINT_S = 240


@dataclass(frozen=True)
class TimeoutPolicy:
    """A bounded, progress-aware budget for one challenge."""

    profile: str
    initial_timeout_s: int
    max_timeout_s: int
    extension_s: int
    stall_timeout_s: int
    max_extensions: int
    long_lane: bool
    reason: str
    # Non-extreme policies may promote one extension at a time to this cap
    # when the solver is still making objective progress at the hard cap.
    # ``None`` preserves the fixed-budget behavior for explicit extreme and
    # small test policies.
    escalation_timeout_s: int | None = None


@dataclass(frozen=True)
class SwarmRunOutcome:
    """Result and termination metadata returned by the shared runner."""

    result: Any
    elapsed_s: float
    timed_out: bool
    stalled: bool
    timeout_reason: str | None
    extension_count: int
    policy: TimeoutPolicy
    admission_wait_s: float = 0.0


def cap_timeout_policy(policy: TimeoutPolicy, cap_s: int | float) -> TimeoutPolicy:
    """Apply an external benchmark/attempt cap without dropping policy state.

    Adapters often need a shorter wall-clock budget than the live coordinator.
    Keeping this operation in one place prevents adaptive fields such as
    ``escalation_timeout_s`` from being silently lost when a policy is copied.
    """
    cap = max(1, int(cap_s))
    capped_max = min(policy.max_timeout_s, cap)
    capped_extension = min(policy.extension_s or cap, cap)
    capped_escalation = (
        min(policy.escalation_timeout_s, cap)
        if policy.escalation_timeout_s is not None
        else None
    )
    return replace(
        policy,
        initial_timeout_s=min(policy.initial_timeout_s, cap),
        max_timeout_s=capped_max,
        extension_s=capped_extension,
        escalation_timeout_s=capped_escalation,
        max_extensions=max(
            0,
            math.ceil(
                max(0, capped_max - min(policy.initial_timeout_s, cap))
                / max(1, capped_extension)
            ),
        ),
    )


_HARD_WORDS = re.compile(r"(?i)(?<![a-z0-9])(hard|expert|advanced|difficult)(?![a-z0-9])")
_EXTREME_WORDS = re.compile(r"(?i)(?<![a-z0-9])(extreme|insane|nightmare)(?![a-z0-9])")
_DIFFICULTY_LEVEL = re.compile(r"(?i)difficulty[-_ ]?([0-9]+)")
_BINARY_SUFFIXES = {".elf", ".exe", ".dll", ".so", ".bin", ".out", ".dylib", ".o"}
_HEAVY_SUFFIXES = {".pcap", ".pcapng", ".raw", ".img", ".dump", ".dmp", ".zip", ".7z", ".tar", ".xz", ".gz", ".mp4"}


def _text(meta: Any) -> str:
    tags = " ".join(str(tag) for tag in (getattr(meta, "tags", None) or []))
    difficulty = getattr(meta, "difficulty", None)
    return " ".join(
        (
            str(getattr(meta, "name", "")),
            str(getattr(meta, "category", "")),
            tags,
            f"difficulty-{difficulty}" if difficulty is not None else "",
        )
    )


def _artifact_signals(challenge_dir: str | Path) -> tuple[bool, bool, int]:
    """Return (binary, heavy, total_bytes) from local files only."""
    dist = Path(challenge_dir) / "distfiles"
    if not dist.is_dir():
        return False, False, 0

    binary = False
    heavy = False
    total = 0
    try:
        for item in dist.rglob("*"):
            if not item.is_file():
                continue
            try:
                size = item.stat().st_size
                with item.open("rb") as handle:
                    head = handle.read(64)
            except OSError:
                continue
            total += size
            suffix = item.suffix.lower()
            binary = binary or suffix in _BINARY_SUFFIXES or head[:4] == b"\x7fELF" or head[:2] == b"MZ"
            heavy = heavy or suffix in _HEAVY_SUFFIXES or size >= 25 * 1024 * 1024
    except OSError:
        pass
    return binary, heavy, total


def build_timeout_policy(meta: Any, challenge_dir: str | Path, settings: Any | None = None) -> TimeoutPolicy:
    """Classify any CTF category into a bounded difficulty profile.

    Explicit difficulty labels are preferred.  File/service evidence can
    promote a challenge when the CTF metadata omits a label, but never raises
    the budget beyond the configured caps.
    """
    settings = settings or object()
    initial = max(60, int(getattr(settings, "challenge_timeout_initial_s", 300)))
    hard_cap = max(initial, int(getattr(settings, "challenge_timeout_hard_s", 900)))
    extreme_cap = max(hard_cap, int(getattr(settings, "challenge_timeout_extreme_s", 1200)))
    stall = max(30, int(getattr(settings, "challenge_timeout_stall_s", 180)))
    extension = max(30, int(getattr(settings, "challenge_timeout_extension_s", 300)))

    label = _text(meta)
    category = str(getattr(meta, "category", "")).casefold()
    binary_family = any(token in category for token in ("reverse", "reversing", "rev", "pwn", "binary", "exploit"))
    service_family = any(token in category for token in ("web", "pwn", "binary", "exploit"))
    has_service = bool(
        str(getattr(meta, "connection_info", "")).strip()
        or str(getattr(meta, "connection_mode", "")).strip()
    )
    binary, heavy, total_bytes = _artifact_signals(challenge_dir)

    difficulty_match = _DIFFICULTY_LEVEL.search(label)
    difficulty_level = int(difficulty_match.group(1)) if difficulty_match else 0

    if _EXTREME_WORDS.search(label) or difficulty_level >= 5:
        return TimeoutPolicy("extreme", initial, extreme_cap, extension, stall, max(0, math.ceil((extreme_cap - initial) / extension)), True, "explicit extreme difficulty label")

    if _HARD_WORDS.search(label) or difficulty_level >= 4 or heavy or (binary and binary_family):
        reason = "explicit hard difficulty label" if _HARD_WORDS.search(label) or difficulty_level >= 4 else "artifact/service complexity signal"
        if heavy:
            reason = "large or analysis-heavy artifact"
        elif binary:
            reason = "binary artifact in reverse/pwn family"
        return TimeoutPolicy("hard", initial, hard_cap, extension, stall, max(0, math.ceil((hard_cap - initial) / extension)), True, reason, extreme_cap)

    # A service-backed challenge with multiple local artifacts is allowed one
    # bounded extension even when the platform omitted a difficulty tag.
    if has_service and service_family and (heavy or total_bytes >= 2 * 1024 * 1024):
        return TimeoutPolicy("service-complex", initial, hard_cap, extension, stall, max(0, math.ceil((hard_cap - initial) / extension)), True, "service plus local complexity signal", extreme_cap)

    # Even when metadata is sparse, a solver that is making meaningful
    # progress should not be killed exactly at the normal checkpoint.  Keep
    # the challenge out of the scarce long-lane queue, but allow bounded
    # progress-earned extensions up to the hard cap.  A stalled normal task
    # still terminates at the initial budget, so this does not turn every
    # challenge into an unconditional 900-second run.
    return TimeoutPolicy(
        "normal",
        initial,
        hard_cap,
        extension,
        stall,
        max(0, math.ceil((hard_cap - initial) / extension)),
        False,
        "progress-aware default budget",
        extreme_cap,
    )


def _progress_snapshot(swarm: Any) -> tuple[Any, ...]:
    snapshot = getattr(swarm, "progress_snapshot", None)
    if callable(snapshot):
        value = snapshot()
        return tuple(sorted(value.items())) if isinstance(value, dict) else (value,)
    return ()


async def run_swarm_with_policy(swarm: Any, policy: TimeoutPolicy, poll_interval_s: float = 10.0) -> SwarmRunOutcome:
    """Run a swarm until completion, bounded deadline, or observed stall.

    ``asyncio.wait`` deliberately leaves the task alive at a soft checkpoint;
    this lets a progressing solver continue without restarting its sandbox.
    At the hard deadline/stall boundary the task is cancelled and reaped.
    """
    started = time.monotonic()
    task = asyncio.create_task(swarm.run(), name=f"timeout-managed-{getattr(swarm.meta, 'name', 'challenge')}")
    checkpoint = started + policy.initial_timeout_s
    hard_deadline = started + policy.max_timeout_s
    last_snapshot = _progress_snapshot(swarm)
    last_progress = started
    progress_since_checkpoint = False
    extensions = 0
    timeout_reason: str | None = None
    stalled = False
    observation_recorded = False
    extension_slot_held = False
    admission_wait_s = 0.0

    async def acquire_extension_slot(now: float) -> bool:
        """Acquire the shared extension slot for either extension path."""
        nonlocal extension_slot_held, admission_wait_s
        admission = getattr(swarm, "extension_admission", None)
        if admission is None or extension_slot_held:
            return True
        wait_budget = min(
            max(0.0, policy.stall_timeout_s - max(0.0, now - last_progress)),
            max(0.0, hard_deadline - now),
        )
        wait_started = time.monotonic()
        acquire = getattr(admission, "acquire", None)
        if callable(acquire):
            acquired = await acquire(wait_budget)
        else:
            acquired = await admission.try_acquire()
        admission_wait_s += time.monotonic() - wait_started
        if not acquired:
            record = getattr(swarm, "record_timeout_event", None)
            if callable(record):
                record("extension_denied", reason="extension_slot_unavailable")
            return False
        extension_slot_held = True
        record = getattr(swarm, "record_timeout_event", None)
        if callable(record) and admission_wait_s > 0.01:
            record("extension_admission_wait", wait_s=round(admission_wait_s, 3))
        return True

    async def ensure_long_lane_for_escalation() -> bool:
        """Reserve a coordinator long lane when a normal task is promoted."""
        ensure = getattr(swarm, "ensure_long_lane", None)
        if not callable(ensure):
            return True
        decision = ensure()
        if inspect.isawaitable(decision):
            decision = await decision
        return bool(decision)

    try:
        while True:
            remaining = min(checkpoint, hard_deadline) - time.monotonic()
            if remaining <= 0:
                remaining = 0
            done, _ = await asyncio.wait({task}, timeout=min(max(0.25, poll_interval_s), remaining) if remaining else 0)
            now = time.monotonic()
            if done:
                try:
                    result = task.result()
                except asyncio.CancelledError:
                    result = None
                except Exception:
                    result = None
                return SwarmRunOutcome(
                    result, round(now - started, 3), False, False, None, extensions, policy,
                    admission_wait_s=round(admission_wait_s, 3),
                )

            heartbeat = getattr(swarm, "record_monitor_heartbeat", None)
            if callable(heartbeat):
                heartbeat()
            snapshot = _progress_snapshot(swarm)
            if not observation_recorded and now - started >= min(OBSERVATION_CHECKPOINT_S, policy.initial_timeout_s):
                observation_recorded = True
                record = getattr(swarm, "record_timeout_event", None)
                if callable(record):
                    activity = getattr(swarm, "activity_snapshot", None)
                    activity_value = activity() if callable(activity) else {}
                    record(
                        "early_checkpoint",
                        elapsed_s=round(now - started, 3),
                        progress=snapshot,
                        activity=activity_value,
                    )
            if snapshot != last_snapshot:
                last_snapshot = snapshot
                last_progress = now
                progress_since_checkpoint = True
                record = getattr(swarm, "record_timeout_event", None)
                if callable(record):
                    record("progress", kind="meaningful_result")

            if now < checkpoint:
                continue

            # A hard/normal task can earn a further, one-extension-at-a-time
            # promotion up to the configured extreme cap.  This is deliberately
            # gated by the same objective-progress and stall checks as ordinary
            # extensions; an idle solver never receives a free 1,200/10,800 s
            # wait.  Explicit extreme policies already use their final cap.
            if (
                extensions >= policy.max_extensions
                and policy.escalation_timeout_s is not None
                and policy.max_timeout_s < policy.escalation_timeout_s
                and progress_since_checkpoint
            ):
                eligible = True
                quality = getattr(swarm, "progress_eligible_for_extension", None)
                if callable(quality):
                    try:
                        eligible = bool(quality(extensions))
                    except TypeError:
                        eligible = bool(quality())
                if eligible and now - last_progress <= policy.stall_timeout_s:
                    if not await ensure_long_lane_for_escalation():
                        timeout_reason = "long_lane_unavailable"
                        stalled = True
                        record = getattr(swarm, "record_timeout_event", None)
                        if callable(record):
                            record("long_lane_denied", reason=timeout_reason)
                        break
                    if not await acquire_extension_slot(now):
                        timeout_reason = "extension_slot_unavailable"
                        stalled = True
                        break
                    previous_cap = policy.max_timeout_s
                    next_cap = min(policy.escalation_timeout_s, previous_cap + policy.extension_s)
                    if next_cap <= previous_cap:
                        # A partially filled final interval must not create an
                        # extension-count invariant where count > max_extensions.
                        continue
                    policy = replace(
                        policy,
                        max_timeout_s=next_cap,
                        max_extensions=max(policy.max_extensions, extensions + 1),
                    )
                    hard_deadline = started + policy.max_timeout_s
                    extensions += 1
                    checkpoint = min(hard_deadline, checkpoint + policy.extension_s)
                    progress_since_checkpoint = False
                    record = getattr(swarm, "record_timeout_event", None)
                    if callable(record):
                        record(
                            "policy_escalated",
                            from_max_timeout_s=previous_cap,
                            max_timeout_s=policy.max_timeout_s,
                            extension_count=extensions,
                            reason="continued progress at hard cap",
                        )
                    continue

            if extensions < policy.max_extensions and now < hard_deadline:
                eligible = True
                quality = getattr(swarm, "progress_eligible_for_extension", None)
                if callable(quality):
                    try:
                        eligible = bool(quality(extensions))
                    except TypeError:
                        # Compatibility with small test/fallback swarms that
                        # expose the older zero-argument quality hook.
                        eligible = bool(quality())
                if progress_since_checkpoint and eligible and now - last_progress <= policy.stall_timeout_s:
                    if not await acquire_extension_slot(now):
                        timeout_reason = "extension_slot_unavailable"
                        stalled = True
                        break
                    extensions += 1
                    checkpoint = min(hard_deadline, checkpoint + policy.extension_s)
                    progress_since_checkpoint = False
                    record = getattr(swarm, "record_timeout_event", None)
                    if callable(record):
                        record("extended", policy=policy.profile, extension_count=extensions, reason="progress snapshot")
                    continue
                timeout_reason = (
                    "stalled_before_extension"
                    if extensions == 0
                    else "stalled_after_extension"
                )
                stalled = True
                break

            if now - last_progress > policy.stall_timeout_s:
                timeout_reason = "stalled_after_extension" if extensions else "stalled"
                stalled = True
            else:
                timeout_reason = "deadline"
                stalled = False
            break
    finally:
        if not task.done():
            kill = getattr(swarm, "kill", None)
            if callable(kill):
                kill()
            await asyncio.gather(task, return_exceptions=True)
            stop = getattr(swarm, "stop", None)
            if callable(stop):
                await stop()
        # Release only after the timed-out swarm has stopped using its
        # extension resources. Otherwise the next challenge can acquire the
        # slot while the previous solver is still being reaped.
        admission = getattr(swarm, "extension_admission", None)
        if extension_slot_held and admission is not None:
            admission.release()

    elapsed = round(time.monotonic() - started, 3)
    record = getattr(swarm, "record_timeout_event", None)
    if callable(record):
        record("terminated", policy=policy.profile, extension_count=extensions, reason=timeout_reason or "deadline")
    confirmed_flag = getattr(swarm, "confirmed_flag", None)
    if confirmed_flag:
        from backend.solver_base import FLAG_FOUND, SolverResult

        confirmed_result = getattr(swarm, "winner", None) or SolverResult(
            flag=str(confirmed_flag),
            status=FLAG_FOUND,
            findings_summary="Flag confirmed before timeout cleanup.",
            step_count=0,
            cost_usd=0.0,
            log_path="",
        )
        return SwarmRunOutcome(
            confirmed_result, elapsed, False, False, None, extensions, policy,
            admission_wait_s=round(admission_wait_s, 3),
        )
    return SwarmRunOutcome(
        None, elapsed, True, stalled, timeout_reason or "deadline", extensions, policy,
        admission_wait_s=round(admission_wait_s, 3),
    )
