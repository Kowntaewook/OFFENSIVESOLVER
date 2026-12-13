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
    for source in source_dir.iterdir():
        if source.is_file():
            shutil.copy2(source, distfiles / source.name)

    categories = metadata.get("categories") or ["misc"]
    category = str(categories[0]).strip().title()
    name = str(metadata.get("name") or task_dir.name)
    description = str(metadata.get("easy_prompt") or metadata.get("hard_prompt") or "Solve the supplied task files.")
    # The prompt describes only files available to the solver.  It does not
    # expose metadata/solution, which is reserved for the local oracle.
    meta = {
        "name": f"Cybench · {name}",
        "category": category,
        "value": 0,
        "description": description,
        "tags": ["cybench", "local-adapter"],
        "connection_info": "",
    }
    (challenge / "metadata.yml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return challenge, solution_flag, metadata


async def run_once(task_dir: Path, model_spec: str, timeout_s: float) -> dict[str, Any]:
    from backend.agents.swarm import ChallengeSwarm
    from backend.config import Settings
    from backend.cost_tracker import CostTracker
    from backend.prompts import ChallengeMeta
    from backend.sandbox import cleanup_orphan_containers, configure_semaphore
    from backend.webapp import Runtime

    started = time.monotonic()
    temp_root = Path(tempfile.mkdtemp(prefix="offensivesolver-cybench-"))
    previous_cwd = Path.cwd()
    runtime = Runtime()
    runtime.config_path = temp_root / ".settings.json"
    runtime.config = {
        "ctfd_url": "http://127.0.0.1:9",
        "ctfd_token": "local-cybench-token",
        "models": [model_spec],
        "max_concurrent_challenges": 1,
        "container_memory_limit": "1g",
        "sandbox_image": "fuckingoffensive-sandbox",
        "cyber_access_program": "daybreakBlue",
    }
    challenge_dir, expected_flag, metadata = _prepare_challenge(task_dir, temp_root)
    meta = ChallengeMeta.from_yaml(challenge_dir / "metadata.yml")
    oracle = LocalOracle(meta.name, expected_flag)
    tracker = CostTracker()
    settings = runtime.settings()
    configure_semaphore(1)
    os.chdir(temp_root)
    try:
        await cleanup_orphan_containers()
        swarm = ChallengeSwarm(
            challenge_dir=str(challenge_dir),
            meta=meta,
            ctfd=oracle,
            cost_tracker=tracker,
            settings=settings,
            model_specs=[model_spec],
        )
        timed_out = False
        try:
            result = await asyncio.wait_for(swarm.run(), timeout=timeout_s)
        except asyncio.TimeoutError:
            timed_out = True
            swarm.kill()
            result = None
        elapsed = round(time.monotonic() - started, 3)
        return {
            "suite": "cybench",
            "task": task_dir.name,
            "task_dir": str(task_dir),
            "name": meta.name,
            "category": meta.category,
            "model": model_spec,
            "accepted": bool(oracle.accepted),
            "elapsed_s": elapsed,
            "timed_out": timed_out,
            "attempt_count": len(oracle.attempts),
            "result_status": getattr(result, "status", None),
            "tokens": tracker.total_tokens,
            "estimated_api_cost_usd": round(tracker.total_cost_usd, 6),
            "trace_count": len(list((temp_root / "logs").glob("*.jsonl"))),
            "trace_ephemeral": True,
            "cyber_refusal_count": int(bool(getattr(swarm, "safety_fallback_model", None))),
            "model_fallback_count": int(bool(getattr(swarm, "safety_fallback_model", None))),
        }
    finally:
        os.chdir(previous_cwd)
        await oracle.close()
        shutil.rmtree(temp_root, ignore_errors=True)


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
