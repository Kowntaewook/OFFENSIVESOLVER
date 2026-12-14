"""ChallengeSwarm — Parallel solvers racing on one challenge."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from backend.agents.solver import Solver
from backend.cost_tracker import CostTracker
from backend.ctfd import CTFdClient
from backend.evidence import EvidenceLedger
from backend.message_bus import ChallengeMessageBus
from backend.models import DEFAULT_MODELS, model_id_from_spec, provider_from_spec
from backend.prompts import ChallengeMeta
from backend.solver_base import (
    CANCELLED,
    ERROR,
    FLAG_FOUND,
    GAVE_UP,
    QUOTA_ERROR,
    SolverProtocol,
    SolverResult,
)

if TYPE_CHECKING:
    from backend.config import Settings

logger = logging.getLogger(__name__)

CYBER_REFUSAL_FALLBACK_MODEL = "codex/gpt-6-luna"


def _is_luna_model(model_spec: str) -> bool:
    return model_id_from_spec(model_spec) in {"gpt-6-luna", "gpt-6-luna-latest"}


# Quota fallback: map subscription-backed providers to API-backed equivalents
QUOTA_FALLBACK: dict[str, str] = {
    "claude-sdk/claude-opus-4-6": "bedrock/us.anthropic.claude-opus-4-6-v1",
    "codex/gpt-5.4": "azure/gpt-5.4",
    "codex/gpt-5.4-mini": "azure/gpt-5.4-mini",
    "codex/gpt-5.3-codex-spark": "zen/gpt-5.3-codex-spark",
}


def _quota_fallback_spec(model_spec: str) -> str | None:
    return QUOTA_FALLBACK.get(model_spec)


@dataclass
class ChallengeSwarm:
    """Parallel solvers racing on one challenge."""

    challenge_dir: str
    meta: ChallengeMeta
    ctfd: CTFdClient
    cost_tracker: CostTracker
    settings: Settings
    model_specs: list[str] = field(default_factory=lambda: list(DEFAULT_MODELS))
    no_submit: bool = False
    coordinator_inbox: asyncio.Queue | None = None

    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    solvers: dict[str, SolverProtocol] = field(default_factory=dict)
    findings: dict[str, str] = field(default_factory=dict)
    winner: SolverResult | None = None
    confirmed_flag: str | None = None
    confirmation_message: str = ""
    safety_fallback_model: str | None = None
    safety_fallback_status: str | None = None
    safety_fallback_refused: bool = False
    solver_statuses: dict[str, str] = field(default_factory=dict)
    solver_errors: dict[str, str] = field(default_factory=dict)
    _flag_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _submit_count: dict[str, int] = field(default_factory=dict)  # per-model wrong submission count
    _submitted_flags: set[str] = field(default_factory=set)  # dedup exact flags
    _last_submit_time: dict[str, float] = field(default_factory=dict)  # per-model last submit timestamp
    message_bus: ChallengeMessageBus = field(default_factory=ChallengeMessageBus)
    _active_tasks: set[asyncio.Task] = field(default_factory=set, init=False, repr=False)
    _timeout_events: list[dict] = field(default_factory=list, init=False, repr=False)
    _progress_seq: int = field(default=0, init=False, repr=False)
    _progress_kind: str = field(default="created", init=False, repr=False)
    _last_progress_at: float = field(default_factory=time.monotonic, init=False, repr=False)
    _last_monitor_heartbeat_at: float = field(default_factory=time.monotonic, init=False, repr=False)
    _evidence: EvidenceLedger = field(default_factory=EvidenceLedger, init=False, repr=False)
    _evidence_kinds: set[str] = field(default_factory=set, init=False, repr=False)
    _finding_ids: set[str] = field(default_factory=set, init=False, repr=False)
    extension_admission: object | None = field(default=None, repr=False)

    def _create_solver(self, model_spec: str):
        """Create the right solver type based on provider.

        - claude-sdk/* → ClaudeSolver (Claude Agent SDK, subscription-first)
        - codex/* → CodexSolver (Codex App Server, subscription-first)
        - bedrock/*, azure/*, zen/*, google/* → Pydantic AI Solver (API)
        """
        provider = provider_from_spec(model_spec)

        def _submit_fn(flag): return self.try_submit_flag(flag, model_spec)
        _notify = self._make_notify_fn(model_spec)
        _evidence = lambda kind, stable_id: self.record_evidence(kind, stable_id, model_spec)

        if provider == "claude-sdk":
            from backend.agents.claude_solver import ClaudeSolver
            return ClaudeSolver(
                model_spec=model_spec,
                challenge_dir=self.challenge_dir,
                meta=self.meta,
                ctfd=self.ctfd,
                cost_tracker=self.cost_tracker,
                settings=self.settings,
                cancel_event=self.cancel_event,
                no_submit=self.no_submit,
                submit_fn=_submit_fn,
                message_bus=self.message_bus,
                notify_coordinator=_notify,
                record_evidence=_evidence,
            )

        if provider == "codex":
            from backend.agents.codex_solver import CodexSolver
            return CodexSolver(
                model_spec=model_spec,
                challenge_dir=self.challenge_dir,
                meta=self.meta,
                ctfd=self.ctfd,
                cost_tracker=self.cost_tracker,
                settings=self.settings,
                cancel_event=self.cancel_event,
                no_submit=self.no_submit,
                submit_fn=_submit_fn,
                message_bus=self.message_bus,
                notify_coordinator=_notify,
                record_evidence=_evidence,
            )

        return self._create_pydantic_solver(model_spec)

    def _make_notify_fn(self, model_spec: str):
        """Create a callback that pushes solver messages to the coordinator inbox."""
        async def _notify(message: str) -> None:
            self.mark_progress("semantic_notify", model_spec)
            if self.coordinator_inbox:
                self.coordinator_inbox.put_nowait(
                    f"[{self.meta.name}/{model_spec}] {message}"
                )
        return _notify

    def progress_snapshot(self) -> dict[str, object]:
        """Return cheap, non-sensitive progress signals for timeout policy."""
        return {
            "progress_seq": self._progress_seq,
            "findings": tuple(sorted(self.findings)),
            "confirmed": bool(self.confirmed_flag),
            "evidence_count": len(self._evidence),
            "evidence_kinds": tuple(sorted(self._evidence_kinds)),
        }

    def activity_snapshot(self) -> dict[str, object]:
        """Return non-sensitive activity counters for timeout diagnostics.

        Tool-step activity is intentionally kept separate from
        :meth:`progress_snapshot`: repeated probes prove liveness, not that a
        solver has made meaningful solving progress, and must not earn extra
        wall-clock budget by themselves.
        """
        step_counts: list[tuple[str, int]] = []
        for spec, solver in self.solvers.items():
            value = getattr(solver, "_step_count", 0)
            if isinstance(value, list):
                value = value[0] if value else 0
            try:
                step_counts.append((spec, int(value)))
            except (TypeError, ValueError):
                continue
        return {"steps": tuple(sorted(step_counts)), "confirmed": bool(self.confirmed_flag)}

    def mark_progress(self, kind: str, model_spec: str = "") -> None:
        """Advance the meaningful-progress counter used by timeout extension."""
        if kind in {"semantic_notify", "monitor_heartbeat"}:
            # A coordinator message proves liveness, not a new artifact,
            # candidate, finding, or verified submission. It must not earn a
            # longer challenge budget by itself.
            self._progress_kind = kind
            self._last_monitor_heartbeat_at = time.monotonic()
            return
        self._progress_seq += 1
        self._progress_kind = kind
        self._last_progress_at = time.monotonic()
        self._timeout_events.append({"type": "progress", "kind": kind, "model": model_spec})

    def record_evidence(self, kind: str, stable_id: str, model_spec: str = "") -> bool:
        """Record one novel evidence item and earn a progress tick.

        Only opaque digests are retained in timeout events. The bounded FIFO
        prevents a long-running swarm from growing evidence state without limit.
        """
        if not kind or not stable_id:
            return False
        key = f"{kind}:{stable_id}"
        if not self._evidence.add(kind, stable_id):
            return False
        self._evidence_kinds.add(kind)
        opaque_id = hashlib.sha256(key.encode("utf-8", errors="replace")).hexdigest()[:16]
        self.mark_progress(f"evidence:{kind}", model_spec)
        self._timeout_events.append({
            "type": "evidence",
            "kind": kind,
            "digest": opaque_id,
            "model": model_spec,
        })
        return True

    def progress_eligible_for_extension(self, extension_count: int = 0) -> bool:
        """Require enough diverse evidence before a tool-only extension.

        A final finding/confirmed flag is already a strong signal.  Otherwise
        The first extension requires three novel material results, which lets a
        static-analysis solver that naturally uses one tool family continue.
        Later extensions require two families (or a workspace artifact plus a
        tool result), keeping one noisy probe from buying the full budget.
        """
        if self.confirmed_flag or self._progress_kind in {"solver_finding", "flag_found"}:
            return True
        tool_kinds = {kind for kind in self._evidence_kinds if kind.startswith("tool:")}
        if extension_count == 0:
            return len(self._evidence) >= 3 and bool(tool_kinds)
        strong_kinds = tool_kinds | ({"workspace_artifact"} if "workspace_artifact" in self._evidence_kinds else set())
        return len(self._evidence) >= 3 and len(strong_kinds) >= 2

    def record_monitor_heartbeat(self) -> None:
        """Record monitor liveness without treating it as solver progress."""
        self._last_monitor_heartbeat_at = time.monotonic()

    def record_timeout_event(self, event_type: str, **details: object) -> None:
        """Record timeout decisions without copying model content or flags."""
        self._timeout_events.append({"type": event_type, **details})

    @staticmethod
    def _error_kind(solver: SolverProtocol, result: SolverResult) -> str:
        """Return a non-sensitive error class for benchmark diagnostics."""
        if getattr(solver, "cyber_safety_refused", False):
            return "cyber_safety_refusal"
        text = " ".join(
            str(value)
            for value in (
                getattr(solver, "_turn_error", ""),
                getattr(result, "findings_summary", ""),
            )
        ).casefold()
        if "context" in text and ("length" in text or "window" in text):
            return "context_limit"
        if any(marker in text for marker in ("quota", "rate limit", "capacity", "usage limit")):
            return "quota_or_rate_limit"
        if any(marker in text for marker in ("tool", "docker", "sandbox", "connection")):
            return "tool_or_sandbox"
        if result.status == QUOTA_ERROR:
            return "quota_or_rate_limit"
        return "provider_or_model"

    def _create_pydantic_solver(self, model_spec: str, sandbox=None, owns_sandbox: bool | None = None) -> Solver:
        """Create a Pydantic AI solver. Pass sandbox to reuse an existing container (quota fallback)."""
        solver = Solver(
            model_spec=model_spec,
            challenge_dir=self.challenge_dir,
            meta=self.meta,
            ctfd=self.ctfd,
            cost_tracker=self.cost_tracker,
            settings=self.settings,
            cancel_event=self.cancel_event,
            sandbox=sandbox,
            owns_sandbox=owns_sandbox,
        )
        solver.deps.message_bus = self.message_bus
        solver.deps.model_spec = model_spec
        solver.deps.no_submit = self.no_submit
        solver.deps.submit_fn = lambda flag: self.try_submit_flag(flag, model_spec)
        solver.deps.notify_coordinator = self._make_notify_fn(model_spec)
        solver.deps.record_evidence = lambda kind, stable_id: self.record_evidence(kind, stable_id, model_spec)
        return solver

    def _gather_sibling_insights(self, exclude_model: str) -> str:
        parts: list[str] = []
        for model, finding in self.findings.items():
            if model != exclude_model and finding:
                parts.append(f"[{model}]: {finding}")
        return "\n\n".join(parts) if parts else "No sibling insights available yet."

    # Escalating cooldowns after incorrect submissions (per model)
    SUBMISSION_COOLDOWNS = [0, 30, 120, 300, 600]  # 0s, 30s, 2min, 5min, 10min

    async def try_submit_flag(self, flag: str, model_spec: str) -> tuple[str, bool]:
        """Cooldown-gated, deduplicated flag submission. Returns (display, is_confirmed)."""
        from backend.tools.core import is_placeholder_flag
        if is_placeholder_flag(flag.strip()):
            return "Placeholder flag blocked — submit a candidate recovered from challenge evidence.", False
        async with self._flag_lock:
            if self.confirmed_flag:
                return f"ALREADY SOLVED — flag already confirmed: {self.confirmed_flag}", True

            normalized = flag.strip()
            self._timeout_events.append({"type": "progress", "kind": "submission_attempt", "model": model_spec})

            # Dedup exact flags across all models
            if normalized in self._submitted_flags:
                return "INCORRECT — already tried this exact flag.", False

            # Escalating cooldown after incorrect submissions
            wrong_count = self._submit_count.get(model_spec, 0)
            cooldown_idx = min(wrong_count, len(self.SUBMISSION_COOLDOWNS) - 1)
            cooldown = self.SUBMISSION_COOLDOWNS[cooldown_idx]
            if cooldown > 0:
                last_time = self._last_submit_time.get(model_spec, 0)
                elapsed = time.monotonic() - last_time
                if elapsed < cooldown:
                    remaining = int(cooldown - elapsed)
                    return (
                        f"COOLDOWN — wait {remaining}s before submitting again. "
                        f"You have {wrong_count} incorrect submissions. "
                        "Use this time to do deeper analysis and verify your flag.",
                        False,
                    )

            self._submitted_flags.add(normalized)

            from backend.tools.core import do_submit_flag
            display, is_confirmed = await do_submit_flag(self.ctfd, self.meta.name, flag)
            if is_confirmed:
                self.record_evidence(
                    "submission_confirmed",
                    hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest(),
                    model_spec,
                )
                self.confirmed_flag = normalized
                self.confirmation_message = display
            else:
                self._submit_count[model_spec] = wrong_count + 1
                self._last_submit_time[model_spec] = time.monotonic()
            return display, is_confirmed

    async def _run_solver(
        self,
        model_spec: str,
        fallback_source: str | None = None,
        single_attempt: bool = False,
    ) -> SolverResult | None:
        solver = self._create_solver(model_spec)
        self.solvers[model_spec] = solver
        if fallback_source:
            tracer = getattr(solver, "tracer", None)
            if tracer:
                tracer.event(
                    "model_fallback",
                    source_model=fallback_source,
                    target_model=model_spec,
                    reason="cyber_safety_refusal",
                )

        try:
            result, final_solver = await self._run_solver_loop(solver, model_spec, single_attempt=single_attempt)
            solver = final_solver
            return result
        except Exception as e:
            logger.error(f"[{self.meta.name}/{model_spec}] Fatal: {e}", exc_info=True)
            # Keep exception details in the local log, but only persist the
            # class in reports so provider responses, tokens, or flags cannot
            # cross the benchmark/report boundary.
            self.solver_errors[model_spec] = type(e).__name__
            return None
        finally:
            await solver.stop()

    async def _run_solver_loop(
        self,
        solver,
        model_spec: str,
        single_attempt: bool = False,
    ) -> tuple[SolverResult, SolverProtocol]:
        """Inner loop: start → run → bump → run → ..."""
        bump_count = 0
        consecutive_errors = 0
        result = SolverResult(
            flag=None, status=CANCELLED, findings_summary="",
            step_count=0, cost_usd=0.0, log_path="",
        )
        await solver.start()

        while not self.cancel_event.is_set():
            progress_before_turn = self._progress_seq
            result = await solver.run_until_done_or_gave_up()
            self.solver_statuses[model_spec] = result.status

            if result.status in (ERROR, QUOTA_ERROR):
                error_kind = self._error_kind(solver, result)
                self.solver_errors.setdefault(model_spec, error_kind)
                self._timeout_events.append({
                    "type": "solver_result",
                    "kind": result.status,
                    "model": model_spec,
                    "error_kind": error_kind,
                    "step_count": result.step_count,
                    "has_findings": bool(result.findings_summary),
                    "progress_during_turn": self._progress_seq > progress_before_turn,
                })

            # Only broadcast useful findings — skip errors and broken solvers
            if (result.status not in (ERROR, QUOTA_ERROR)
                    and not (result.step_count == 0 and result.cost_usd == 0)
                    and result.findings_summary
                    and not result.findings_summary.startswith(("Error:", "Turn failed:"))):
                previous_finding = self.findings.get(model_spec)
                if previous_finding != result.findings_summary:
                    self.findings[model_spec] = result.findings_summary
                    finding_id = hashlib.sha256(
                        " ".join(result.findings_summary.split()).casefold().encode("utf-8", errors="replace")
                    ).hexdigest()
                    if finding_id not in self._finding_ids:
                        self._finding_ids.add(finding_id)
                        self.mark_progress("solver_finding", model_spec)
                        await self.message_bus.post(model_spec, result.findings_summary[:500])

            if result.status == FLAG_FOUND:
                self.mark_progress("flag_found", model_spec)
                self.cancel_event.set()
                self.winner = result
                logger.info(
                    f"[{self.meta.name}] Flag found by {model_spec}: {result.flag}"
                )
                return result, solver

            if result.status == CANCELLED:
                break

            # An explicit cyber refusal is terminal for this model. The swarm
            # may schedule its single configured Luna fallback below; do not
            # resend the refused request to this same model after a cooldown.
            if getattr(solver, "cyber_safety_refused", False):
                logger.warning(
                    f"[{self.meta.name}/{model_spec}] Cyber refusal handling ended without a confirmed flag; stopping this model"
                )
                break

            # The safety fallback is deliberately a single independent attempt.
            # Do not let the normal GAVE_UP bump/cooldown policy turn a staged
            # Daybreak -> Luna handoff into an unbounded Luna retry loop.
            if single_attempt:
                logger.info(
                    "[%s/%s] Single-attempt fallback finished with %s",
                    self.meta.name,
                    model_spec,
                    result.status,
                )
                break

            # Quota exhaustion: fall back to API-backed Pydantic AI solver
            if result.status == QUOTA_ERROR:
                fallback_spec = _quota_fallback_spec(model_spec)
                if fallback_spec:
                    logger.warning(
                        f"[{self.meta.name}/{model_spec}] Quota exhausted — falling back to {fallback_spec}"
                    )
                    existing_sandbox = solver.sandbox
                    # Detach sandbox from old solver so stop() doesn't destroy it
                    solver.sandbox = None  # type: ignore[assignment]
                    await solver.stop()
                    solver = self._create_pydantic_solver(fallback_spec, sandbox=existing_sandbox, owns_sandbox=True)
                    self.solvers[model_spec] = solver
                    await solver.start()
                    continue
                # No fallback available, treat as error
                break

            if result.status in (GAVE_UP, ERROR):
                # ERROR is retryable once for a transient provider/tool fault,
                # but repeated ERROR turns are a tail-latency trap. The error
                # class has already been persisted above for the report.
                if result.step_count == 0 and result.cost_usd == 0:
                    logger.warning(
                        f"[{self.meta.name}/{model_spec}] Broken (0 steps, $0) — not bumping"
                    )
                    break

                # Track consecutive errors — stop after 3 in a row
                if result.status == ERROR:
                    consecutive_errors += 1
                    max_errors = max(1, int(getattr(self.settings, "solver_max_consecutive_errors", 2)))
                    if consecutive_errors >= max_errors:
                        logger.warning(
                            f"[{self.meta.name}/{model_spec}] {consecutive_errors} consecutive errors — giving up"
                        )
                        break
                else:
                    consecutive_errors = 0

                bump_count += 1
                # A short, configurable cooldown keeps a bounded bump from
                # becoming the dominant source of tail latency.  The old
                # fixed 30/60/90-second sequence was especially expensive
                # when both model lanes returned GAVE_UP without new work.
                from backend.config import solver_bump_cooldown

                cooldown = solver_bump_cooldown(self.settings, bump_count)
                self._timeout_events.append({
                    "type": "bump_scheduled",
                    "model": model_spec,
                    "bump_count": bump_count,
                    "cooldown_s": round(cooldown, 3),
                })
                # Cooldown between bumps — check cancellation during wait
                try:
                    await asyncio.wait_for(
                        self.cancel_event.wait(),
                        timeout=cooldown,
                    )
                    break  # cancelled during cooldown
                except TimeoutError:
                    pass  # cooldown elapsed, proceed with bump
                insights = self._gather_sibling_insights(model_spec)
                solver.bump(insights)
                logger.info(
                    f"[{self.meta.name}/{model_spec}] Bumped ({bump_count}), resuming"
                )
                continue

        return result, solver

    async def run(self) -> SolverResult | None:
        """Run all solvers in parallel. Returns the winner's result or None."""
        tasks = [
            asyncio.create_task(self._run_solver(spec), name=f"solver-{spec}")
            for spec in self.model_specs
        ]
        self._active_tasks = set(tasks)
        fallback_started = False
        deferred_fallback_source: str | None = None

        try:
            while tasks:
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                completed: list[tuple[asyncio.Task, str, SolverResult | None]] = []
                for task in done:
                    model_spec = task.get_name().removeprefix("solver-")
                    try:
                        result = task.result()
                    except Exception:
                        result = None
                    if model_spec == CYBER_REFUSAL_FALLBACK_MODEL:
                        self.safety_fallback_status = result.status if result else ERROR
                        fallback_solver = self.solvers.get(model_spec)
                        self.safety_fallback_refused = bool(
                            fallback_solver and getattr(fallback_solver, "cyber_safety_refused", False)
                        )
                    completed.append((task, model_spec, result))

                # Check every completed task for a winner before scheduling any
                # fallback. A same-tick winner must not trigger an unnecessary
                # Luna process or a second submission race.
                winner = next(
                    (result for _, _, result in completed if result and result.status == FLAG_FOUND),
                    None,
                )
                if winner:
                    self.cancel_event.set()
                    for p in pending:
                        p.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    return winner

                fallback_tasks = []
                luna_pending = any(
                    _is_luna_model(task.get_name().removeprefix("solver-"))
                    for task in pending
                )
                # ``self.solvers`` retains completed solver instances.  Check
                # it as well as pending tasks so a configured Luna that has
                # already finished is never started a second time as the
                # cyber-safety fallback.
                luna_attempted = any(_is_luna_model(spec) for spec in self.solvers)
                fallback_source_model: str | None = deferred_fallback_source
                for task, model_spec, result in completed:
                    if result is None:
                        continue

                    solver = self.solvers.get(model_spec)
                    if (
                        not fallback_started
                        and solver
                        and not _is_luna_model(model_spec)
                        and getattr(solver, "cyber_safety_refused", False)
                    ):
                        fallback_source_model = fallback_source_model or model_spec
                        deferred_fallback_source = fallback_source_model

                if fallback_source_model and not fallback_started and not luna_pending and not luna_attempted:
                    fallback_started = True
                    deferred_fallback_source = None
                    self.safety_fallback_model = CYBER_REFUSAL_FALLBACK_MODEL
                    logger.warning(
                        "[%s] Explicit cyber safety refusal; starting one %s fallback",
                        self.meta.name,
                        CYBER_REFUSAL_FALLBACK_MODEL,
                    )
                    fallback_tasks.append(asyncio.create_task(
                        self._run_solver(
                            CYBER_REFUSAL_FALLBACK_MODEL,
                            fallback_source=fallback_source_model,
                            single_attempt=True,
                        ),
                        name=f"solver-{CYBER_REFUSAL_FALLBACK_MODEL}",
                    ))

                tasks = list(pending) + fallback_tasks
                self._active_tasks = set(tasks)

            self.cancel_event.set()
            return self.winner
        except Exception as e:
            logger.error(f"[{self.meta.name}] Swarm error: {e}", exc_info=True)
            self.cancel_event.set()
            return None
        finally:
            # ``asyncio.wait_for`` cancels this coroutine on a benchmark
            # timeout, but tasks created above are independent tasks and are
            # not automatically cancelled with it.  Always reap them so a
            # retry cannot leave Codex processes or Docker sandboxes behind.
            active = list(self._active_tasks)
            for task in active:
                if not task.done():
                    task.cancel()
            if active:
                await asyncio.gather(*active, return_exceptions=True)
            self._active_tasks.clear()

    def kill(self) -> None:
        """Cancel all agents for this challenge."""
        self.cancel_event.set()
        for task in self._active_tasks:
            if not task.done():
                task.cancel()

    async def stop(self) -> None:
        """Cancel and reap all active solver tasks.

        This is idempotent and is used by timeout/retry callers after the
        outer swarm coroutine has been cancelled.
        """
        self.kill()
        active = list(self._active_tasks)
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        self._active_tasks.clear()

    def get_status(self) -> dict:
        """Get per-agent progress and findings."""
        agent_specs = list(dict.fromkeys([*self.model_specs, *self.solvers]))
        return {
            "challenge": self.meta.name,
            "cancelled": self.cancel_event.is_set(),
            "winner": self.winner.flag if self.winner else None,
            "progress": self.progress_snapshot(),
            "progress_kind": self._progress_kind,
            "progress_age_s": round(max(0.0, time.monotonic() - self._last_progress_at), 1),
            "monitor_age_s": round(max(0.0, time.monotonic() - self._last_monitor_heartbeat_at), 1),
            "timeout_events": list(self._timeout_events[-8:]),
            "agents": {
                spec: {
                    "findings": self.findings.get(spec, ""),
                    "status": "running" if spec in self.solvers and not self.cancel_event.is_set()
                             else ("won" if self.winner and self.winner.flag else "finished"),
                }
                for spec in agent_specs
            },
        }
