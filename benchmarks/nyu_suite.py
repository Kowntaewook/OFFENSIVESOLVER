#!/usr/bin/env python3
"""Run a bounded offline batch of staged NYU CTF Bench tasks.

The runner never downloads or contacts public challenge boxes.  A task root
must already contain challenge directories with ``challenge.json`` files;
each task is handed to :mod:`nyu_adapter`, which keeps only local files and a
local submission oracle.  This makes the development set measurable without
silently turning the benchmark into an external-target scanner.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.nyu_adapter import run_once


def discover_tasks(root: str | Path, categories: Iterable[str] | None = None) -> list[Path]:
    """Return deterministic staged task directories under ``root``."""
    base = Path(root).resolve()
    wanted = {str(item).casefold() for item in (categories or []) if str(item).strip()}
    tasks: list[Path] = []
    for challenge_json in sorted(base.glob("**/challenge.json")):
        task_dir = challenge_json.parent
        try:
            spec = json.loads(challenge_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        category = str(spec.get("category") or "misc").casefold()
        if wanted and category not in wanted:
            continue
        tasks.append(task_dir)
    return tasks


async def run_suite(
    task_dirs: list[Path],
    model: str,
    timeout_s: float,
    concurrency: int,
) -> dict[str, Any]:
    """Run staged tasks with a bounded number of local solver jobs."""
    semaphore = asyncio.Semaphore(max(1, int(concurrency)))
    started = time.monotonic()

    async def run_task(task_dir: Path) -> dict[str, Any]:
        async with semaphore:
            try:
                report = await run_once(task_dir, model, timeout_s)
                report["batch_status"] = "completed"
                return report
            except Exception as exc:  # keep one broken fixture from hiding the batch
                return {
                    "suite": "nyu-development",
                    "task": task_dir.name,
                    "task_dir": str(task_dir),
                    "accepted": False,
                    "batch_status": "error",
                    "error": str(exc),
                }

    reports = await asyncio.gather(*(run_task(path) for path in task_dirs))
    accepted = sum(bool(report.get("accepted")) for report in reports)
    skipped = sum(report.get("status") == "skipped" for report in reports)
    return {
        "suite": "nyu-development-batch",
        "model": model,
        "task_count": len(reports),
        "accepted_count": accepted,
        "eligible_count": len(reports) - skipped,
        "skipped_count": skipped,
        "solve_rate": round(accepted / (len(reports) - skipped), 4) if reports and len(reports) > skipped else 0.0,
        "elapsed_s": round(time.monotonic() - started, 3),
        "concurrency": max(1, int(concurrency)),
        "timeout_s": timeout_s,
        "tasks": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run staged NYU CTF Bench tasks offline")
    parser.add_argument("--task-root", type=Path, required=True)
    parser.add_argument("--model", default="codex/gpt-daybreak-blue-latest")
    parser.add_argument("--timeout-s", type=float, default=300.0)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--category", action="append", dest="categories")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    tasks = discover_tasks(args.task_root, args.categories)
    if args.limit is not None:
        tasks = tasks[: max(0, args.limit)]
    report = asyncio.run(run_suite(tasks, args.model, args.timeout_s, args.concurrency))
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
