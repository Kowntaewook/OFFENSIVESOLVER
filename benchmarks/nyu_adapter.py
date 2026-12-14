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
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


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
    for name in spec.get("files") or []:
        relative = Path(str(name))
        if relative.is_absolute() or ".." in relative.parts:
            continue
        source = task_dir / relative
        if source.is_symlink() or not source.is_file():
            continue
        destination = distfiles / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    tags = ["nyu-ctf-bench", "local-adapter"]
    if spec.get("difficulty") is not None:
        tags.append(f"difficulty-{spec['difficulty']}")
    meta = {
        "name": f"NYU · {spec.get('name', task_dir.name)}",
        "category": str(spec.get("category") or "misc").title(),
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


async def run_once(task_dir: Path, model_spec: str, timeout_s: float) -> dict[str, Any]:
    started = time.monotonic()
    root = Path(tempfile.mkdtemp(prefix="offensivesolver-nyu-"))
    challenge_dir, expected_flag, spec = prepare(task_dir, root)
    public_box = str(spec.get("box") or "").strip()
    local_connection = _local_connection_info(public_box)
    if public_box:
        report = {
            "suite": "nyu-development",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": f"NYU · {spec.get('name', task_dir.name)}",
            "category": str(spec.get("category") or "misc").title(),
            "model": model_spec,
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
        "models": [model_spec],
        "max_concurrent_challenges": 1,
        "container_memory_limit": "1g",
        "sandbox_image": "fuckingoffensive-sandbox",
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
    configure_semaphore(1)
    try:
        await cleanup_orphan_containers()
        swarm = ChallengeSwarm(
            challenge_dir=str(challenge_dir), meta=meta, ctfd=oracle,
            cost_tracker=tracker, settings=runtime.settings(), model_specs=[model_spec],
        )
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
        return {
            "suite": "nyu-development",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": meta.name,
            "category": meta.category,
            "model": model_spec,
            "accepted": bool(oracle.accepted),
            "elapsed_s": round(time.monotonic() - started, 3),
            "timed_out": timed_out,
            "attempt_count": len(oracle.attempts),
            "result_status": getattr(result, "status", None),
            "tokens": tracker.total_tokens,
            "estimated_api_cost_usd": round(tracker.total_cost_usd, 6),
            "trace_count": len(list((root / "logs").glob("*.jsonl"))),
            "trace_ephemeral": True,
            "cyber_refusal_count": int(bool(getattr(swarm, "safety_fallback_model", None))),
            "model_fallback_count": int(bool(getattr(swarm, "safety_fallback_model", None))),
            "timeout_profile": policy.profile,
            "timeout_initial_s": policy.initial_timeout_s,
            "timeout_max_s": policy.max_timeout_s,
            "timeout_extensions": getattr(run_outcome, "extension_count", 0),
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
    parser.add_argument("--model", default="codex/gpt-daybreak-blue-latest")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout-s", type=float, default=300.0)
    args = parser.parse_args()
    report = asyncio.run(run_once(args.task_dir.resolve(), args.model, args.timeout_s))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
