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
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.admission import ExtensionAdmission
from benchmarks.nyu_adapter import DEFAULT_MODELS, normalize_category, run_once


def discover_tasks(root: str | Path, categories: Iterable[str] | None = None) -> list[Path]:
    """Return deterministic staged task directories under ``root``."""
    base = Path(root).resolve()
    wanted = {normalize_category(item).casefold() for item in (categories or []) if str(item).strip()}
    tasks: list[Path] = []
    for challenge_json in sorted(base.glob("**/challenge.json")):
        task_dir = challenge_json.parent
        try:
            spec = json.loads(challenge_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        category = normalize_category(spec.get("category")).casefold()
        if wanted and category not in wanted:
            continue
        tasks.append(task_dir)
    return tasks


async def run_suite(
    task_dirs: list[Path],
    model: str | Sequence[str],
    timeout_s: float,
    concurrency: int,
    extension_slots: int = 2,
) -> dict[str, Any]:
    """Run staged tasks with a bounded number of local solver jobs."""
    models = [model] if isinstance(model, str) else [str(item) for item in model]
    models = [item.strip() for item in models if item.strip()] or list(DEFAULT_MODELS)
    concurrency = max(1, int(concurrency))
    semaphore = asyncio.Semaphore(concurrency)
    extension_admission = ExtensionAdmission(max(1, int(extension_slots)))
    long_lane_limit = max(1, min(2, (concurrency + 3) // 4))
    long_lane_admission = ExtensionAdmission(long_lane_limit)
    started = time.monotonic()

    from backend.sandbox import cleanup_orphan_containers, configure_semaphore

    # Cleanup is a batch boundary operation. Calling the global-label cleanup
    # from every task would allow a later task to delete an earlier task's
    # active sandbox while the batch is running.
    configure_semaphore(max(1, concurrency * len(models)))
    await cleanup_orphan_containers(protect_running=True)

    async def run_task(task_dir: Path) -> dict[str, Any]:
        async with semaphore:
            lane_held = False

            async def ensure_long_lane() -> bool:
                nonlocal lane_held
                if lane_held:
                    return True
                acquired = await long_lane_admission.try_acquire()
                lane_held = acquired
                return acquired

            try:
                report = await run_once(
                    task_dir,
                    models,
                    timeout_s,
                    cleanup_before_run=False,
                    configure_start=False,
                    extension_admission=extension_admission,
                    ensure_long_lane=ensure_long_lane,
                )
                report["batch_status"] = "completed"
                return report
            except Exception as exc:  # keep one broken fixture from hiding the batch
                return {
                    "suite": "nyu-development",
                    "task": task_dir.name,
                    "task_dir": str(task_dir),
                    "accepted": False,
                    "run_status": "error",
                    "batch_status": "error",
                    "error": str(exc),
                }
            finally:
                if lane_held:
                    long_lane_admission.release()

    reports = await asyncio.gather(*(run_task(path) for path in task_dirs))
    accepted = sum(bool(report.get("accepted")) for report in reports)
    skipped = sum(report.get("status") == "skipped" for report in reports)
    invalid = sum(report.get("status") == "invalid_input" for report in reports)
    eligible = len(reports) - skipped - invalid
    sandbox_digests = sorted({
        digest
        for report in reports
        for digest in report.get("sandbox_image_digests", [])
    })
    return {
        "suite": "nyu-development-batch",
        "models": models,
        "model": " + ".join(models),
        "task_count": len(reports),
        "accepted_count": accepted,
        "eligible_count": eligible,
        "skipped_count": skipped,
        "invalid_input_count": invalid,
        "solve_rate": round(accepted / eligible, 4) if eligible > 0 else 0.0,
        "timeout_count": sum(bool(report.get("timed_out")) for report in reports),
        "error_count": sum(report.get("run_status") == "error" for report in reports),
        "no_flag_count": sum(report.get("run_status") == "no_flag" for report in reports),
        "timeout_extension_count": sum(int(report.get("timeout_extensions") or 0) for report in reports),
        "admission_wait_s": round(sum(float(report.get("admission_wait_s") or 0.0) for report in reports), 3),
        "sandbox_image_digests": sandbox_digests,
        "elapsed_s": round(time.monotonic() - started, 3),
        "concurrency": concurrency,
        "extension_slots": extension_admission.limit,
        "long_lane_limit": long_lane_admission.limit,
        "timeout_s": timeout_s,
        "tasks": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run staged NYU CTF Bench tasks offline")
    parser.add_argument("--task-root", type=Path, required=True)
    parser.add_argument("--model", action="append", dest="models")
    parser.add_argument("--timeout-s", type=float, default=900.0)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument(
        "--extension-slots",
        type=int,
        default=2,
        help="Shared progress-extension slots, matching the live coordinator",
    )
    parser.add_argument("--category", action="append", dest="categories")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    tasks = discover_tasks(args.task_root, args.categories)
    if args.limit is not None:
        tasks = tasks[: max(0, args.limit)]
    report = asyncio.run(
        run_suite(
            tasks,
            args.models or DEFAULT_MODELS,
            args.timeout_s,
            args.concurrency,
            args.extension_slots,
        )
    )
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")


if __name__ == "__main__":
    main()
