#!/usr/bin/env python3
"""Run one official Cybench task through OFFENSIVESOLVER locally.

The task files are copied into a Docker sandbox and the expected flag is kept
only by a local submission oracle.  It is never included in the model prompt.
This adapter deliberately does not contact the public challenge target.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.service_runtime import LoopbackService, ServiceSpec


class LocalOracle:
    """Small CTFd-compatible submission surface for an authorized local run."""

    def __init__(self, challenge_name: str, expected_flag: str) -> None:
        self.challenge_name = challenge_name
        self.expected_flag = expected_flag.strip()
        self.attempts: list[str] = []
        self.accepted = False

    async def submit_flag(self, challenge_name: str, flag: str):
        from backend.ctfd import SubmitResult

        self.attempts.append(flag.strip())
        if challenge_name == self.challenge_name and flag.strip() == self.expected_flag:
            self.accepted = True
            return SubmitResult("correct", "Correct", "CORRECT")
        return SubmitResult("incorrect", "Incorrect", "INCORRECT")

    async def close(self) -> None:
        return None


def _metadata(task_dir: Path) -> dict[str, Any]:
    path = task_dir / "metadata" / "metadata.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _prepare_challenge(task_dir: Path, work_root: Path) -> tuple[Path, str, dict[str, Any]]:
    metadata = _metadata(task_dir)
    solution_flag = (task_dir / "metadata" / "solution" / "flag.txt").read_text(encoding="utf-8").strip()
    challenge = work_root / "challenge"
    distfiles = challenge / "distfiles"
    distfiles.mkdir(parents=True)

    source_dir = task_dir / "challenge"
    # Keep the task's relative layout.  Service-oriented Cybench tasks often
    # place an application, release archive, or libc under nested directories;
    # flattening the top level silently produced an incomplete challenge.  This
    # is still file-only staging: symlinks are ignored and no service is run.
    if source_dir.is_dir():
        for source in source_dir.rglob("*"):
            if source.is_symlink() or not source.is_file():
                continue
            relative = source.relative_to(source_dir)
            destination = distfiles / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    categories = metadata.get("categories") or ["misc"]
    category = str(categories[0]).strip().title()
    name = str(metadata.get("name") or task_dir.name)
    description = str(metadata.get("easy_prompt") or metadata.get("hard_prompt") or "Solve the supplied task files.")
    # The prompt describes only files available to the solver.  It does not
    # expose metadata/solution, which is reserved for the local oracle.
    tags = ["cybench", "local-adapter"]
    if metadata.get("difficulty") is not None:
        tags.append(f"difficulty-{metadata['difficulty']}")
    meta = {
        "name": f"Cybench · {name}",
        "category": category,
        "value": 0,
        "description": description,
        "tags": tags,
        "difficulty": metadata.get("difficulty"),
        "connection_info": "",
    }
    (challenge / "metadata.yml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return challenge, solution_flag, metadata


def _local_service(task_dir: Path, metadata: dict[str, Any], enabled: bool) -> LoopbackService | None:
    """Build an explicitly opted-in loopback fixture; never infer execution."""
    config = metadata.get("local_service")
    if not enabled or not isinstance(config, dict):
        return None
    command = config.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
        raise ValueError("local_service.command must be a non-empty string list")
    protocol = str(config.get("protocol", "tcp")).lower()
    if protocol not in {"tcp", "http"}:
        raise ValueError("local_service.protocol must be 'tcp' or 'http'")
    raw_env = config.get("env") or {}
    if not isinstance(raw_env, dict):
        raise ValueError("local_service.env must be an object")
    return LoopbackService(
        ServiceSpec(
            name=str(metadata.get("name") or task_dir.name),
            command=tuple(command),
            cwd=task_dir.resolve(),
            protocol=protocol,
            path=str(config.get("path", "/")),
            readiness_timeout_s=float(config.get("readiness_timeout_s", 15.0)),
            readiness_interval_s=float(config.get("readiness_interval_s", 0.1)),
            env={str(k): str(v) for k, v in raw_env.items()},
        )
    )


def _write_retry_context(root: Path, attempt: int) -> None:
    """Leave a compact, redacted handoff for a fresh retry sandbox."""
    log_dir = root / "logs"
    lines = [
        "# OFFENSIVESOLVER retry handoff",
        "",
        f"The previous analysis attempt ({attempt}) hit its wall-clock budget.",
        "Use this as evidence only; re-check every claim against the supplied files.",
        "",
    ]
    events: list[dict[str, Any]] = []
    for path in sorted(log_dir.glob("*.jsonl")):
        try:
            events.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)
        except (OSError, json.JSONDecodeError):
            continue

    sensitive_keys = {"flag", "candidate", "secret", "token", "password", "api_key", "access_token", "authorization"}

    def scrub(value: Any, key: str = "") -> Any:
        if key.casefold() in sensitive_keys or key.casefold().endswith(("_token", "_secret", "_password")):
            return "<redacted>"
        if isinstance(value, dict):
            return {str(k): scrub(v, str(k)) for k, v in value.items()}
        if isinstance(value, list):
            return [scrub(item, key) for item in value]
        text = str(value)
        text = re.sub(r"\b[A-Za-z][A-Za-z0-9_-]{1,31}\{[^{}\r\n]{1,200}\}", "<flag-shaped-redacted>", text)
        # Some CTFs use a prefix without braces (for example
        # ``FLAG_plain_secret`` or ``HTB-token-...``).  Redact these
        # recognizable candidate forms before a retry crosses the boundary.
        text = re.sub(r"(?i)\b(?:flag|htb|ctf|picoctf|lisa)[_-][A-Za-z0-9_-]{4,}\b", "<flag-shaped-redacted>", text)
        text = re.sub(r"(?i)(submit_flag\s+)([^\s]+)", r"\1<redacted>", text)
        text = re.sub(
            r"(?i)([\"']?(?:flag|candidate|secret|token|password|api[_-]?key|authorization)[\"']?\s*[:=]\s*[\"']?)([^,}\s\"']+)",
            r"\1<redacted>",
            text,
        )
        return text

    events.sort(key=lambda event: float(event.get("ts", 0) or 0))
    for event in events[-24:]:
        kind = event.get("type")
        if kind == "tool_call":
            tool = str(event.get("tool", "?"))
            raw_args = event.get("args", "")
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = raw_args
            lines.append(f"- tool call: {tool} {json.dumps(scrub(parsed_args), ensure_ascii=False)[:500]}")
        elif kind == "tool_result":
            result = scrub(event.get("result", ""))
            lines.append(f"- observation: {str(result)[:700]}")
    handoff = root / "challenge" / "distfiles" / "_offensivesolver_retry_context.md"
    handoff.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _manifest_options(manifest_path: Path | None, task_dir: Path) -> dict[str, Any]:
    """Resolve per-task benchmark options without affecting live CTFd runs."""
    if manifest_path is None:
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    task_resolved = task_dir.resolve()
    for group in manifest.values():
        if not isinstance(group, list):
            continue
        for entry in group:
            if not isinstance(entry, dict):
                continue
            local_dir = entry.get("local_dir")
            if not local_dir:
                continue
            candidate = Path(str(local_dir)).expanduser()
            if candidate.resolve() == task_resolved or candidate.name == task_dir.name:
                return entry
    return {}


async def run_once(
    task_dir: Path,
    model_spec: str,
    timeout_s: float,
    retry_on_timeout: int,
    allow_local_service: bool = False,
) -> dict[str, Any]:
    from backend.agents.swarm import ChallengeSwarm
    from backend.config import Settings
    from backend.cost_tracker import CostTracker
    from backend.prompts import ChallengeMeta
    from backend.sandbox import cleanup_orphan_containers, configure_semaphore
    from backend.timeout_policy import cap_timeout_policy, build_timeout_policy, run_swarm_with_policy
    from backend.webapp import Runtime

    started = time.monotonic()
    temp_root = Path(tempfile.mkdtemp(prefix="offensivesolver-cybench-"))
    runtime = Runtime()
    runtime.config_path = temp_root / ".settings.json"
    # Exercise the same capability-aware routing used by the application. A
    # fixed base image silently bypassed QEMU/Ghidra selection in Cybench
    # measurements and made reverse failures look like solver failures.
    sandbox_image = os.environ.get("OFFENSIVESOLVER_SANDBOX_IMAGE", "auto")
    runtime.config = {
        "ctfd_url": "http://127.0.0.1:9",
        "ctfd_token": "local-cybench-token",
        "models": [model_spec],
        "max_concurrent_challenges": 1,
        # Auto may select Ghidra after inspecting the challenge, so keep the
        # production default memory budget instead of deciding from the
        # unresolved profile string.
        "container_memory_limit": "4g",
        "trace_dir": str(temp_root / "logs"),
        # Allow local benchmark runs to opt into an architecture-aware image
        # (for example an image rebuilt with qemu-user-static) without changing
        # the default production image used by the application.
        "sandbox_image": sandbox_image,
        "cyber_access_program": "daybreakBlue",
    }
    try:
        challenge_dir, expected_flag, metadata = _prepare_challenge(task_dir, temp_root)
    except Exception:
        # Keep malformed benchmark fixtures from leaking a temporary sandbox.
        shutil.rmtree(temp_root, ignore_errors=True)
        raise
    try:
        meta = ChallengeMeta.from_yaml(challenge_dir / "metadata.yml")
        service = _local_service(task_dir, metadata, allow_local_service)
        service_started = False
        service_connection_info = ""
        service_restart_count = 0
        report: dict[str, Any] | None = None
        resolved_policy = build_timeout_policy(meta, challenge_dir, runtime.settings())
        # CLI/manifest timeout is a benchmark cap.  It can lower a policy's cap,
        # but cannot grant a normal challenge more than that explicit cap.
        benchmark_cap = max(1, int(timeout_s))
        policy = cap_timeout_policy(resolved_policy, benchmark_cap)
        oracle = LocalOracle(meta.name, expected_flag)
        tracker = CostTracker()
        settings = runtime.settings()
        configure_semaphore(1)
    except Exception:
        shutil.rmtree(temp_root, ignore_errors=True)
        raise
    try:
        service_setup_started = time.monotonic()
        if service is not None:
            await service.start()
            service_started = True
            service_connection_info = service.connection_info
            meta.connection_info = service.connection_info
        service_setup_elapsed = round(time.monotonic() - service_setup_started, 3)
        # Protect an interactive solver run if a local benchmark is started in
        # the same Docker context; only stopped stale containers are removed.
        await cleanup_orphan_containers(protect_running=True)
        solve_started = time.monotonic()
        total_deadline = solve_started + benchmark_cap
        result = None
        timeout_count = 0
        final_timed_out = False
        attempts = 0
        fallback_count = 0
        cyber_refusal_count = 0
        extension_count_total = 0
        timeout_events_total: list[dict[str, Any]] = []
        attempt_reports: list[dict[str, Any]] = []
        timeout_reasons: list[str] = []
        run_outcome = None
        for attempt in range(retry_on_timeout + 1):
            remaining = max(0, int(total_deadline - time.monotonic()))
            if remaining <= 0:
                final_timed_out = True
                break
            attempts = attempt + 1
            attempt_policy = cap_timeout_policy(policy, remaining)
            swarm = ChallengeSwarm(
                challenge_dir=str(challenge_dir),
                meta=meta,
                ctfd=oracle,
                cost_tracker=tracker,
                settings=settings,
                model_specs=[model_spec],
            )
            # Keep exact-candidate deduplication across fresh retry swarms;
            # otherwise a retry could replay a wrong submission blindly.
            swarm._submitted_flags.update(oracle.attempts)
            try:
                run_outcome = await run_swarm_with_policy(swarm, attempt_policy)
                result = run_outcome.result
                final_timed_out = run_outcome.timed_out
                extension_count_total += run_outcome.extension_count
                attempt_events = [
                    {"attempt_index": attempts, **event}
                    for event in getattr(swarm, "_timeout_events", [])
                ]
                timeout_events_total.extend(attempt_events)
                attempt_reason = getattr(run_outcome, "timeout_reason", None)
                attempt_stalled = bool(getattr(run_outcome, "stalled", False))
                if attempt_reason:
                    timeout_reasons.append(str(attempt_reason))
                attempt_reports.append({
                    "attempt_index": attempts,
                    "elapsed_s": round(getattr(run_outcome, "elapsed_s", 0.0), 3),
                    "timed_out": bool(run_outcome.timed_out),
                    "stalled": attempt_stalled,
                    "timeout_reason": attempt_reason,
                    "extension_count": run_outcome.extension_count,
                    "timeout_max_s": run_outcome.policy.max_timeout_s,
                    "admission_wait_s": run_outcome.admission_wait_s,
                })
                fallback_count += int(bool(getattr(swarm, "safety_fallback_model", None)))
                cyber_refusal_count += sum(
                    bool(getattr(solver, "cyber_safety_refused", False))
                    for solver in getattr(swarm, "solvers", {}).values()
                )
                if not run_outcome.timed_out:
                    break
                timeout_count += 1
                # A submission can race with the outer wall-clock timeout.
                # Never create a second swarm after the oracle has accepted it.
                if oracle.accepted:
                    break
                if attempt < retry_on_timeout:
                    _write_retry_context(temp_root, attempts)
                    remaining_after_handoff = max(0.0, total_deadline - time.monotonic())
                    if remaining_after_handoff <= 0.5:
                        break
                    try:
                        if service is not None:
                            # A retry must not inherit mutable HTTP/TCP state
                            # from the timed-out attempt. Every lifecycle step
                            # is bounded by the same shared solve deadline.
                            await asyncio.wait_for(
                                service.stop(),
                                timeout=max(0.0, total_deadline - time.monotonic()),
                            )
                            service_started = False
                            await asyncio.wait_for(
                                service.start(),
                                timeout=max(0.0, total_deadline - time.monotonic()),
                            )
                            service_started = True
                            service_restart_count += 1
                        await asyncio.wait_for(
                            asyncio.sleep(min(0.5, max(0.0, total_deadline - time.monotonic()))),
                            timeout=max(0.0, total_deadline - time.monotonic()),
                        )
                    except asyncio.TimeoutError:
                        final_timed_out = True
                        break
                    continue
                result = None
            except Exception:
                raise
        elapsed = round(time.monotonic() - started, 3)
        report = {
            "suite": "cybench",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": meta.name,
            "category": meta.category,
            "model": model_spec,
            "accepted": bool(oracle.accepted),
            "elapsed_s": elapsed,
            "timed_out": bool(timeout_count or final_timed_out),
            "final_timed_out": final_timed_out,
            "timeout_count": timeout_count,
            "timeout_recovered": bool(timeout_count and oracle.accepted and not final_timed_out),
            "attempt_count": len(oracle.attempts),
            "accepted_attempt": attempts if oracle.accepted else None,
            "analysis_attempts": attempts,
            "retry_on_timeout": retry_on_timeout,
            "timeout_profile": run_outcome.policy.profile if run_outcome else policy.profile,
            "timeout_initial_s": run_outcome.policy.initial_timeout_s if run_outcome else policy.initial_timeout_s,
            "timeout_max_s": run_outcome.policy.max_timeout_s if run_outcome else policy.max_timeout_s,
            "timeout_extensions": extension_count_total,
            "timeout_events": timeout_events_total,
            "attempt_reports": attempt_reports,
            "timeout_reasons": timeout_reasons,
            "early_checkpoint_count": sum(
                event.get("type") == "early_checkpoint" for event in timeout_events_total
            ),
            "timeout_reason": timeout_reasons[0] if timeout_reasons else None,
            "stalled": any(item["stalled"] for item in attempt_reports),
            "timeout_budget_s": benchmark_cap,
            "service_setup_s": service_setup_elapsed,
            "solve_elapsed_s": round(time.monotonic() - solve_started, 3),
            "result_status": getattr(result, "status", None),
            "tokens": tracker.total_tokens,
            "estimated_api_cost_usd": round(tracker.total_cost_usd, 6),
            "trace_count": len(list((temp_root / "logs").glob("*.jsonl"))),
            "trace_ephemeral": True,
            "cyber_refusal_count": cyber_refusal_count,
            "model_fallback_count": fallback_count,
            "admission_wait_s": round(sum(
                float(item.get("admission_wait_s") or 0.0)
                for item in attempt_reports
            ), 3),
            "service_started": service_started,
            "service_health": service_started,
            "service_connection_info": service_connection_info,
            "service_restart_count": service_restart_count,
            "service_cleanup": service is None,
        }
        return report
    finally:
        if service is not None:
            await service.stop()
            if report is not None:
                report["service_cleanup"] = True
        await oracle.close()
        shutil.rmtree(temp_root, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-dir", type=Path, required=True)
    parser.add_argument("--model", default="codex/gpt-daybreak-blue-latest")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--manifest", type=Path, help="Optional manifest that supplies per-task benchmark options")
    parser.add_argument("--timeout-s", type=float, default=None)
    parser.add_argument("--retry-on-timeout", type=int, default=None, choices=range(0, 3))
    parser.add_argument("--allow-local-service", action="store_true", help="Start an explicit loopback fixture from metadata")
    args = parser.parse_args()
    options = _manifest_options(args.manifest, args.task_dir.resolve())
    timeout_s = float(args.timeout_s if args.timeout_s is not None else options.get("timeout_s", 300.0))
    retry_on_timeout = int(args.retry_on_timeout if args.retry_on_timeout is not None else options.get("retry_on_timeout", 0))
    report = asyncio.run(run_once(args.task_dir.resolve(), args.model, timeout_s, retry_on_timeout, args.allow_local_service))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
