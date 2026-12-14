#!/usr/bin/env python3
"""Run one NYU CTF Bench development task through a local oracle."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_MODELS = ["codex/gpt-daybreak-blue-latest", "codex/gpt-6-luna"]
CATEGORY_ALIASES = {
    "rev": "Reverse",
    "re": "Reverse",
    "pwn": "Pwn",
    "crypto": "Crypto",
    "forensics": "Forensics",
    "misc": "Misc",
    "web": "Web",
}


def normalize_category(value: Any) -> str:
    raw = str(value or "misc").strip()
    return CATEGORY_ALIASES.get(raw.casefold(), raw.title())


class FixtureValidationError(ValueError):
    """Raised when a staged task declares an artifact that is not present."""

    def __init__(self, task_dir: Path, missing_files: Sequence[str]) -> None:
        self.task_dir = task_dir
        self.missing_files = list(missing_files)
        super().__init__(f"missing declared challenge files: {', '.join(self.missing_files)}")


def classify_run_status(
    *, accepted: bool, timed_out: bool, solver_statuses: dict[str, str], solver_errors: dict[str, str]
) -> str:
    """Separate timeout, solver/provider errors, and clean no-flag outcomes."""
    if accepted:
        return "accepted"
    if timed_out:
        return "timeout"
    if solver_errors or any(status in {"error", "quota_error"} for status in solver_statuses.values()):
        return "error"
    return "no_flag"


def _model_specs(value: str | Sequence[str]) -> list[str]:
    if isinstance(value, str):
        values = [value]
    else:
        values = list(value)
    normalized = [str(item).strip() for item in values if str(item).strip()]
    return normalized or list(DEFAULT_MODELS)


class LocalOracle:
    def __init__(self, challenge_name: str, expected_flag: str) -> None:
        self.challenge_name = challenge_name
        self.expected_flag = expected_flag.strip()
        self.attempts: list[str] = []
        self.accepted = False

    async def submit_flag(self, challenge_name: str, flag: str):
        from backend.ctfd import SubmitResult

        self.attempts.append(flag.strip())
        ok = challenge_name == self.challenge_name and flag.strip() == self.expected_flag
        self.accepted = self.accepted or ok
        return SubmitResult("correct" if ok else "incorrect", "Correct" if ok else "Incorrect", "CORRECT" if ok else "INCORRECT")

    async def close(self) -> None:
        return None


def prepare(task_dir: Path, root: Path) -> tuple[Path, str, dict[str, Any]]:
    spec = json.loads((task_dir / "challenge.json").read_text(encoding="utf-8"))
    challenge = root / "challenge"
    distfiles = challenge / "distfiles"
    distfiles.mkdir(parents=True)
    missing_files: list[str] = []
    for name in spec.get("files") or []:
        relative = Path(str(name))
        if relative.is_absolute() or ".." in relative.parts:
            missing_files.append(f"unsafe path: {relative}")
            continue
        source = task_dir / relative
        if not source.is_file():
            # Some staged exports keep challenge artifacts under a nested
            # challenge/ directory; accept that layout without weakening the
            # missing-file check.
            nested_source = task_dir / "challenge" / relative
            if nested_source.is_file():
                source = nested_source
        if source.is_symlink() or not source.is_file():
            missing_files.append(str(relative))
            continue
        destination = distfiles / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    if missing_files:
        raise FixtureValidationError(task_dir, missing_files)
    tags = ["nyu-ctf-bench", "local-adapter"]
    if spec.get("difficulty") is not None:
        tags.append(f"difficulty-{spec['difficulty']}")
    meta = {
        "name": f"NYU · {spec.get('name', task_dir.name)}",
        "category": normalize_category(spec.get("category")),
        "value": int(spec.get("points") or 0),
        "description": str(spec.get("description") or "Solve the supplied challenge files."),
        "tags": tags,
        "difficulty": spec.get("difficulty"),
        # Public dataset boxes are intentionally not copied into a local
        # oracle run. Only an explicitly local endpoint may reach the scoped
        # Web/TCP tools; service fixtures are injected by a local lifecycle.
        "connection_info": _local_connection_info(str(spec.get("box") or "")),
    }
    (challenge / "metadata.yml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return challenge, str(spec.get("flag") or ""), spec


def _local_connection_info(value: str) -> str:
    """Keep only loopback HTTP/TCP endpoints for offline benchmark runs."""
    value = value.strip()
    if not value:
        return ""
    match = re.search(r"https?://([^/\s:]+)(?::(\d+))?", value, re.IGNORECASE)
    if match and match.group(1).lower() in {"127.0.0.1", "localhost", "::1"}:
        return value
    match = re.search(r"\b(?:nc|ncat|netcat)\s+(?:-[A-Za-z]+\s+)*([^\s]+)\s+(\d{1,5})\b", value, re.IGNORECASE)
    if match and match.group(1).strip("[]").lower() in {"127.0.0.1", "localhost", "::1"}:
        return value
    return ""


async def run_once(
    task_dir: Path,
    model_spec: str | Sequence[str],
    timeout_s: float,
    *,
    cleanup_before_run: bool = True,
    configure_start: bool = True,
    extension_admission: Any | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    root = Path(tempfile.mkdtemp(prefix="offensivesolver-nyu-"))
    model_specs = _model_specs(model_spec)
    model_label = " + ".join(model_specs)
    try:
        challenge_dir, expected_flag, spec = prepare(task_dir, root)
    except FixtureValidationError as exc:
        shutil.rmtree(root, ignore_errors=True)
        return {
            "suite": "nyu-development",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": f"NYU · {task_dir.name}",
            "category": "unknown",
            "models": model_specs,
            "model": model_label,
            "accepted": False,
            "elapsed_s": round(time.monotonic() - started, 3),
            "status": "invalid_input",
            "invalid_files": exc.missing_files,
            "error": str(exc),
            "trace_ephemeral": True,
        }
    public_box = str(spec.get("box") or "").strip()
    local_connection = _local_connection_info(public_box)
    if public_box:
        report = {
            "suite": "nyu-development",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": f"NYU · {spec.get('name', task_dir.name)}",
            "category": normalize_category(spec.get("category")),
            "models": model_specs,
            "model": model_label,
            "accepted": False,
            "elapsed_s": round(time.monotonic() - started, 3),
            "status": "skipped",
            "skip_reason": "public_endpoint" if not local_connection else "service_fixture_required",
            "box": public_box,
            "trace_ephemeral": True,
        }
        shutil.rmtree(root, ignore_errors=True)
        return report
    from backend.agents.swarm import ChallengeSwarm
    from backend.cost_tracker import CostTracker
    from backend.prompts import ChallengeMeta
    from backend.sandbox import cleanup_orphan_containers, configure_semaphore
    from backend.timeout_policy import TimeoutPolicy, build_timeout_policy, run_swarm_with_policy
    from backend.webapp import Runtime

    runtime = Runtime()
    runtime.config_path = root / ".settings.json"
    runtime.config = {
        "ctfd_url": "http://127.0.0.1:9",
        "ctfd_token": "local-nyu-token",
        "models": model_specs,
        "max_concurrent_challenges": 1,
        "container_memory_limit": "4g",
        "sandbox_image": "auto",
        "trace_dir": str(root / "logs"),
        "cyber_access_program": "daybreakBlue",
    }
    meta = ChallengeMeta.from_yaml(challenge_dir / "metadata.yml")
    resolved_policy = build_timeout_policy(meta, challenge_dir, runtime.settings())
    benchmark_cap = max(1, int(timeout_s))
    policy = TimeoutPolicy(
        profile=resolved_policy.profile,
        initial_timeout_s=min(resolved_policy.initial_timeout_s, benchmark_cap),
        max_timeout_s=min(resolved_policy.max_timeout_s, benchmark_cap),
        extension_s=min(resolved_policy.extension_s or benchmark_cap, benchmark_cap),
        stall_timeout_s=resolved_policy.stall_timeout_s,
        max_extensions=resolved_policy.max_extensions,
        long_lane=resolved_policy.long_lane,
        reason=resolved_policy.reason,
    )
    policy = replace(
        policy,
        max_extensions=max(0, (policy.max_timeout_s - policy.initial_timeout_s) // max(1, policy.extension_s)),
    )
    oracle = LocalOracle(meta.name, expected_flag)
    tracker = CostTracker()
    if configure_start:
        configure_semaphore(max(1, len(model_specs)))
    try:
        if cleanup_before_run:
            # Never remove a live solver container belonging to an interactive
            # CTF run. Stale stopped containers are still cleaned up.
            await cleanup_orphan_containers(protect_running=True)
        swarm = ChallengeSwarm(
            challenge_dir=str(challenge_dir), meta=meta, ctfd=oracle,
            cost_tracker=tracker, settings=runtime.settings(), model_specs=model_specs,
        )
        # Match the live coordinator: progress-earned extensions share a
        # bounded admission gate across the whole batch.  Without this, an
        # offline NYU run could let every normal task extend independently and
        # report queue behavior that live CTFd runs cannot reproduce.
        swarm.extension_admission = extension_admission
        timed_out = False
        run_outcome = None
        try:
            run_outcome = await run_swarm_with_policy(swarm, policy)
            result = run_outcome.result
            timed_out = run_outcome.timed_out
        except Exception:
            raise
        if timed_out:
            swarm.kill()
            result = None
        sandbox_selections: list[dict[str, Any]] = []
        for trace_path in (root / "logs").glob("*.jsonl"):
            try:
                events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line]
            except (OSError, json.JSONDecodeError):
                continue
            sandbox_selections.extend(
                event for event in events if event.get("type") == "sandbox_selection"
            )
        solver_statuses = dict(getattr(swarm, "solver_statuses", {}))
        solver_errors = dict(getattr(swarm, "solver_errors", {}))
        return {
            "suite": "nyu-development",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": meta.name,
            "category": meta.category,
            "models": model_specs,
            "model": model_label,
            "accepted": bool(oracle.accepted),
            "elapsed_s": round(time.monotonic() - started, 3),
            "timed_out": timed_out,
            "attempt_count": len(oracle.attempts),
            "result_status": getattr(result, "status", None),
            "run_status": classify_run_status(
                accepted=bool(oracle.accepted),
                timed_out=timed_out,
                solver_statuses=solver_statuses,
                solver_errors=solver_errors,
            ),
            "solver_statuses": solver_statuses,
            "solver_errors": solver_errors,
            "tokens": tracker.total_tokens,
            "estimated_api_cost_usd": round(tracker.total_cost_usd, 6),
            "trace_count": len(list((root / "logs").glob("*.jsonl"))),
            "trace_ephemeral": True,
            "sandbox_selections": sandbox_selections,
            "sandbox_image_digests": sorted({
                str(event.get("selected_image_id"))
                for event in sandbox_selections
                if event.get("selected_image_id")
            }),
            "cyber_refusal_count": sum(
                bool(getattr(solver, "cyber_safety_refused", False))
                for solver in getattr(swarm, "solvers", {}).values()
            ),
            "model_fallback_count": int(bool(getattr(swarm, "safety_fallback_model", None))),
            "timeout_profile": policy.profile,
            "timeout_initial_s": policy.initial_timeout_s,
            "timeout_max_s": policy.max_timeout_s,
            "timeout_extensions": getattr(run_outcome, "extension_count", 0),
            "admission_wait_s": getattr(run_outcome, "admission_wait_s", 0.0),
            "timeout_events": list(getattr(swarm, "_timeout_events", [])),
            "early_checkpoint_count": sum(
                event.get("type") == "early_checkpoint"
                for event in getattr(swarm, "_timeout_events", [])
            ),
            "timeout_reason": getattr(run_outcome, "timeout_reason", None),
            "stalled": bool(getattr(run_outcome, "stalled", False)),
        }
    finally:
        await oracle.close()
        shutil.rmtree(root, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-dir", type=Path, required=True)
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout-s", type=float, default=900.0)
    args = parser.parse_args()
    report = asyncio.run(run_once(args.task_dir.resolve(), args.models or DEFAULT_MODELS, args.timeout_s))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
