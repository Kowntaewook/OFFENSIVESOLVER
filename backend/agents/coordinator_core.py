"""Shared coordinator tool logic — called by both Claude SDK and Codex coordinators."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from backend.deps import CoordinatorDeps
from backend.prompts import ChallengeMeta
from backend.solver_base import FLAG_FOUND
from backend.timeout_policy import build_timeout_policy, run_swarm_with_policy
from backend.writeups import generate_writeup

logger = logging.getLogger(__name__)


async def do_fetch_challenges(deps: CoordinatorDeps) -> str:
    challenges = await deps.ctfd.fetch_all_challenges()
    solved = await deps.ctfd.fetch_solved_names()
    result = [
        {
            "name": ch.get("name", "?"),
            "category": ch.get("category", "?"),
            "value": ch.get("value", 0),
            "solves": ch.get("solves", 0),
            "status": "SOLVED" if ch.get("name") in solved else "unsolved",
            "description": (ch.get("description") or "")[:200],
        }
        for ch in challenges
    ]
    return json.dumps(result, indent=2)


async def do_get_solve_status(deps: CoordinatorDeps) -> str:
    solved = await deps.ctfd.fetch_solved_names()
    swarm_status = {name: swarm.get_status() for name, swarm in deps.swarms.items()}
    return json.dumps({"solved": sorted(solved), "active_swarms": swarm_status}, indent=2)


async def do_spawn_swarm(deps: CoordinatorDeps, challenge_name: str) -> str:
    async with deps.spawn_lock:
        finished = [
            name for name, swarm in deps.swarms.items()
            if swarm.cancel_event.is_set()
            or (name in deps.swarm_tasks and deps.swarm_tasks[name].done())
        ]
        for name in finished:
            del deps.swarms[name]
            deps.swarm_tasks.pop(name, None)
            deps.long_lane_active.discard(name)

        if challenge_name in deps.swarms or challenge_name in deps.spawn_reservations:
            return f"Swarm already queued or running for {challenge_name}"
        active_count = len(deps.swarms) + len(deps.spawn_reservations)
        if active_count >= deps.max_concurrent_challenges:
            return f"At capacity ({active_count}/{deps.max_concurrent_challenges} challenges running). Wait for one to finish."
        deps.spawn_reservations.add(challenge_name)

    try:
        if challenge_name not in deps.challenge_dirs:
            ch_data = await deps.ctfd.fetch_challenge_by_name(challenge_name)
            if not ch_data:
                return f"Challenge '{challenge_name}' not found on CTFd"
            output_dir = str(Path(deps.challenges_root))
            ch_dir = await deps.ctfd.pull_challenge(ch_data, output_dir)
            deps.challenge_dirs[challenge_name] = ch_dir
            deps.challenge_metas[challenge_name] = ChallengeMeta.from_yaml(Path(ch_dir) / "metadata.yml")

        from backend.agents.swarm import ChallengeSwarm

        policy = build_timeout_policy(
            deps.challenge_metas[challenge_name],
            deps.challenge_dirs[challenge_name],
            deps.settings,
        )
        if policy.long_lane:
            async with deps.spawn_lock:
                deps.long_lane_active.intersection_update(
                    set(deps.swarms) | deps.spawn_reservations
                )
                if len(deps.long_lane_active) >= deps.long_lane_limit:
                    return (
                        f"Long lane at capacity ({len(deps.long_lane_active)}/{deps.long_lane_limit}). "
                        "Wait for a long challenge to finish."
                    )
                deps.long_lane_active.add(challenge_name)

        swarm = ChallengeSwarm(
            challenge_dir=deps.challenge_dirs[challenge_name],
            meta=deps.challenge_metas[challenge_name],
            ctfd=deps.ctfd,
            cost_tracker=deps.cost_tracker,
            settings=deps.settings,
            model_specs=deps.model_specs,
            no_submit=deps.no_submit,
            coordinator_inbox=deps.coordinator_inbox,
        )
        swarm.extension_admission = deps.extension_admission

        async def _ensure_long_lane() -> bool:
            """Reserve a long lane if a normal task earns escalation time."""
            async with deps.spawn_lock:
                active_swarms = {
                    name
                    for name in deps.swarms
                    if name not in deps.swarm_tasks or not deps.swarm_tasks[name].done()
                }
                deps.long_lane_active.intersection_update(
                    active_swarms | deps.spawn_reservations
                )
                if challenge_name in deps.long_lane_active:
                    return True
                if len(deps.long_lane_active) >= deps.long_lane_limit:
                    return False
                deps.long_lane_active.add(challenge_name)
                return True

        # The timeout runner invokes this only for a productive promotion of a
        # normal task.  It keeps the coordinator's scarce long-lane accounting
        # correct even when the task was initially classified as normal.
        swarm.ensure_long_lane = _ensure_long_lane
        async with deps.spawn_lock:
            deps.spawn_reservations.discard(challenge_name)
            deps.swarms[challenge_name] = swarm

        async def _run_and_cleanup() -> None:
            run_outcome = await run_swarm_with_policy(swarm, policy)
            result = run_outcome.result
            final_policy = run_outcome.policy
            timeout_summary = {
                "timeout_profile": final_policy.profile,
                "timeout_initial_s": final_policy.initial_timeout_s,
                "timeout_max_s": final_policy.max_timeout_s,
                "timeout_extensions": run_outcome.extension_count,
                "elapsed_s": run_outcome.elapsed_s,
                "timeout_events": list(getattr(swarm, "_timeout_events", [])),
            }
            if run_outcome.timed_out:
                deps.results[challenge_name] = {
                    "status": "timeout",
                    "timed_out": True,
                    "stalled": run_outcome.stalled,
                    "timeout_reason": run_outcome.timeout_reason,
                    **timeout_summary,
                }
                logger.warning(
                    "Challenge %s stopped at %ss (%s, %s)",
                    challenge_name,
                    run_outcome.elapsed_s,
                    policy.profile,
                    run_outcome.timeout_reason,
                )
                return
            if result and result.status == FLAG_FOUND:
                confirmed = bool(
                    not deps.no_submit
                    and swarm.confirmed_flag
                    and result.flag
                    and swarm.confirmed_flag.strip() == result.flag.strip()
                )
                outcome: dict[str, object] = {
                    "flag": result.flag,
                    "submit": "confirmed by solver" if confirmed else "DRY RUN",
                    **timeout_summary,
                }
                if swarm.safety_fallback_model:
                    outcome["fallback_model"] = swarm.safety_fallback_model
                deps.results[challenge_name] = outcome
                if confirmed and result.flag:
                    trace_refs = []
                    for model_spec, solver in swarm.solvers.items():
                        tracer = getattr(solver, "tracer", None)
                        trace_path = getattr(tracer, "path", "") if tracer else ""
                        if trace_path:
                            trace_refs.append((model_spec, trace_path))
                    # Do not spend solve-path latency generating Markdown. Keep
                    # only the evidence needed for the explicit UI action.
                    deps.writeup_sources[challenge_name] = {
                        "flag": result.flag,
                        "method_summary": result.method_summary,
                        "submission_message": swarm.confirmation_message,
                        "trace_refs": trace_refs,
                    }
                    outcome["writeup_status"] = "pending"
            elif any(getattr(solver, "cyber_safety_refused", False) for solver in swarm.solvers.values()):
                refused_models = [
                    model_spec for model_spec, solver in swarm.solvers.items()
                    if getattr(solver, "cyber_safety_refused", False)
                ]
                deps.results[challenge_name] = {
                    "status": "cyber_safety_refused" if swarm.safety_fallback_refused or not swarm.safety_fallback_model else "fallback_failed",
                    "retry_count": 1 if swarm.safety_fallback_model else 0,
                    "models": refused_models,
                    "fallback_model": swarm.safety_fallback_model,
                    "fallback_status": swarm.safety_fallback_status,
                    "message": (
                        f"{swarm.safety_fallback_model} 재시도에서도 CTFd 승인 플래그를 얻지 못했습니다."
                        if swarm.safety_fallback_model
                        else "모델이 문제 범위를 확인한 뒤에도 사이버 보안 요청을 거절했습니다."
                    ),
                    **timeout_summary,
                }
                logger.warning(
                    "Challenge %s stopped after one scoped cyber safety retry (%s)",
                    challenge_name,
                    ", ".join(refused_models),
                )
            else:
                # Keep a durable outcome for a normal no-flag/error finish.
                # Without this branch the UI shows the challenge as simply
                # open and a later operator cannot distinguish a clean GAVE_UP
                # from a tool/model crash.
                status = "error" if swarm.solver_errors or result is None else "no_flag"
                deps.results[challenge_name] = {
                    "status": status,
                    "solver_statuses": dict(swarm.solver_statuses),
                    "solver_errors": dict(swarm.solver_errors),
                    **timeout_summary,
                }
                logger.warning(
                    "Challenge %s finished without an approved flag (%s)",
                    challenge_name,
                    status,
                )

        task = asyncio.create_task(_run_and_cleanup(), name=f"swarm-{challenge_name}")
        deps.swarm_tasks[challenge_name] = task
        return f"Swarm spawned for {challenge_name} with {len(deps.model_specs)} models"
    finally:
        async with deps.spawn_lock:
            deps.spawn_reservations.discard(challenge_name)
            if challenge_name not in deps.swarms:
                deps.long_lane_active.discard(challenge_name)


def generate_challenge_writeup(deps: CoordinatorDeps, challenge_name: str) -> str:
    """Generate a confirmed challenge's Markdown report on explicit request."""
    result = deps.results.get(challenge_name)
    if not result or result.get("submit") != "confirmed by solver":
        raise ValueError("CTFd 승인된 풀이가 있는 문제만 롸업을 생성할 수 있습니다.")
    source = deps.writeup_sources.get(challenge_name)
    challenge_dir = deps.challenge_dirs.get(challenge_name)
    meta = deps.challenge_metas.get(challenge_name)
    if not source or not challenge_dir or meta is None:
        raise ValueError("롸업 생성에 필요한 풀이 기록이 없습니다.")

    output_dir = Path(deps.challenges_root).resolve().parent / "writeups"
    path = generate_writeup(
        output_dir=output_dir,
        project_root=Path.cwd(),
        challenge_dir=challenge_dir,
        meta=meta,
        flag=str(source["flag"]),
        method_summary=str(source.get("method_summary") or ""),
        submission_message=str(source.get("submission_message") or ""),
        ctfd_url=deps.ctfd.base_url,
        trace_refs=list(source.get("trace_refs") or []),
    )
    result["writeup_path"] = path
    result["writeup_status"] = "generated"
    result.pop("writeup_error", None)
    return path


async def do_check_swarm_status(deps: CoordinatorDeps, challenge_name: str) -> str:
    swarm = deps.swarms.get(challenge_name)
    if not swarm:
        return f"No swarm running for {challenge_name}"
    return json.dumps(swarm.get_status(), indent=2)


async def do_submit_flag(deps: CoordinatorDeps, challenge_name: str, flag: str) -> str:
    if deps.no_submit:
        return f'DRY RUN — would submit "{flag.strip()}" for {challenge_name}'
    try:
        result = await deps.ctfd.submit_flag(challenge_name, flag)
        return result.display
    except Exception as e:
        return f"submit_flag error: {e}"


async def do_kill_swarm(deps: CoordinatorDeps, challenge_name: str) -> str:
    swarm = deps.swarms.get(challenge_name)
    if not swarm:
        return f"No swarm running for {challenge_name}"
    swarm.kill()
    return f"Swarm for {challenge_name} cancelled"


async def do_bump_agent(deps: CoordinatorDeps, challenge_name: str, model_spec: str, insights: str) -> str:
    swarm = deps.swarms.get(challenge_name)
    if not swarm:
        return f"No swarm running for {challenge_name}"
    solver = swarm.solvers.get(model_spec)
    if not solver:
        return f"No solver for {model_spec} in {challenge_name}"
    solver.bump(insights)
    return f"Bumped {model_spec} on {challenge_name}"


async def do_read_solver_trace(deps: CoordinatorDeps, challenge_name: str, model_spec: str, last_n: int = 20) -> str:
    """Read the last N trace events from a solver's JSONL log."""
    swarm = deps.swarms.get(challenge_name)
    if not swarm:
        return f"No swarm for {challenge_name}"
    solver = swarm.solvers.get(model_spec)
    if not solver:
        return f"No solver for {model_spec}"
    trace_path = getattr(solver, "tracer", None)
    if not trace_path:
        return "No tracer on solver"
    path = trace_path.path if hasattr(trace_path, "path") else str(trace_path)
    try:
        lines = Path(path).read_text().strip().split("\n")
        recent = lines[-last_n:]
        summary = []
        for line in recent:
            try:
                d = json.loads(line)
                t = d.get("type", "?")
                if t == "tool_call":
                    args_str = str(d.get("args", ""))[:100]
                    summary.append(f"step {d.get('step','?')} CALL {d.get('tool','?')}: {args_str}")
                elif t == "tool_result":
                    result_str = str(d.get("result", ""))[:100]
                    summary.append(f"step {d.get('step','?')} RESULT {d.get('tool','?')}: {result_str}")
                elif t in ("finish", "error", "bump", "turn_failed"):
                    summary.append(f"** {t}: {json.dumps({k:v for k,v in d.items() if k != 'ts'})}")
                elif t == "usage":
                    summary.append(f"usage: in={d.get('input_tokens',0)} out={d.get('output_tokens',0)} cost=${d.get('cost_usd',0):.4f}")
                else:
                    summary.append(f"{t}: {str(d)[:80]}")
            except Exception:
                summary.append(line[:100])
        return "\n".join(summary)
    except FileNotFoundError:
        return f"Trace file not found: {path}"
    except Exception as e:
        return f"Error reading trace: {e}"


async def do_broadcast(deps: CoordinatorDeps, challenge_name: str, message: str) -> str:
    """Broadcast a message to all solvers working on a challenge."""
    swarm = deps.swarms.get(challenge_name)
    if not swarm:
        return f"No swarm running for {challenge_name}"
    await swarm.message_bus.broadcast(message)
    return f"Broadcast to all solvers on {challenge_name}"
