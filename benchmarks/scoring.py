"""Transparent scoring and repeat aggregation for OFFENSIVESOLVER evaluations.

This is an operational score for regression tracking, not an official score
for NYU CTF Bench or Cybench. The component weights are deliberately visible
so a benchmark result cannot hide solve-rate regressions behind latency.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


def percentile(values: Iterable[float], fraction: float) -> float | None:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 3)


def _rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    rows = report.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    if "accepted" in report:
        return [{
            "result": "accepted" if report.get("accepted") else "not_solved",
            "attempt_count": report.get("attempt_count", 0),
            "cyber_refusal_count": report.get("cyber_refusal_count", 0),
            "model_fallback_count": report.get("model_fallback_count", 0),
        }]
    return []


def score_report(report: dict[str, Any], *, p95_budget_s: float = 300.0) -> dict[str, Any]:
    """Return a 100-point operational score for one run.

    Weights:
      - 60 solve rate
      - 20 latency (linear p95 score against the configured budget)
      - 10 first-pass acceptance without model fallback
      - 5 no-timeout reliability
      - 5 writeup completion
    """
    rows = _rows(report)
    total = int(report.get("challenge_count") or report.get("total") or len(rows) or 0)
    accepted = int(report.get("accepted_count") if report.get("accepted_count") is not None else sum(row.get("result") == "accepted" for row in rows))
    total = max(total, accepted, 1)
    solve_rate = accepted / total

    latencies = [
        float(row["publish_to_accept_s"])
        for row in rows
        if row.get("publish_to_accept_s") is not None
    ]
    if not latencies and report.get("elapsed_s") is not None:
        latencies = [float(report["elapsed_s"])]
    p50 = percentile(latencies, 0.50)
    p95 = percentile(latencies, 0.95)
    latency_component = 0.0 if p95 is None else max(0.0, 1.0 - min(p95, p95_budget_s) / p95_budget_s)

    fallback_free = sum(
        row.get("result") == "accepted" and not int(row.get("model_fallback_count") or 0)
        for row in rows
    ) / total
    failures = [row for row in rows if row.get("result") not in ("accepted", None)]
    reliability = 1.0 - len(failures) / total
    writeup_ready = sum(row.get("writeup_status") in ("generated", "ready") for row in rows) / total
    # A single-task adapter has no separate writeup field. Treat an accepted
    # run as complete, but do not award completion points to a timeout.
    if not any("writeup_status" in row for row in rows):
        writeup_ready = 1.0 if accepted == total else 0.0

    score = 60 * solve_rate + 20 * latency_component + 10 * fallback_free + 5 * reliability + 5 * writeup_ready
    return {
        "score": round(score, 3),
        "solve_rate": round(solve_rate, 4),
        "accepted": accepted,
        "total": total,
        "p50_s": p50,
        "p95_s": p95,
        "fallback_free_rate": round(fallback_free, 4),
        "reliability": round(reliability, 4),
        "writeup_rate": round(writeup_ready, 4),
        "p95_budget_s": p95_budget_s,
    }


def failure_types(report: dict[str, Any]) -> dict[str, int]:
    rows = _rows(report)
    failures: Counter[str] = Counter()
    if report.get("timed_out"):
        failures["timeout:run"] += 1
    if int(report.get("analysis_attempts") or 0) > 1:
        failures["timeout_retry"] += int(report["analysis_attempts"]) - 1
    for row in rows:
        if row.get("result") not in ("accepted", None):
            failures["not_accepted"] += 1
        if int(row.get("cyber_refusal_count") or 0):
            failures["cyber_refusal"] += 1
        if int(row.get("model_fallback_count") or 0):
            failures["model_fallback"] += 1
        if int(row.get("attempt_count") or 0) > 1:
            failures["multiple_submissions"] += 1
    for timeout in report.get("timeouts") or []:
        failures[f"timeout:{timeout}"] += 1
    return dict(sorted(failures.items()))


def aggregate_reports(reports: list[dict[str, Any]], *, suite: str, p95_budget_s: float = 300.0) -> dict[str, Any]:
    scores = [score_report(report, p95_budget_s=p95_budget_s) for report in reports]
    durations = [
        float(report.get("duration_s") or report.get("elapsed_s"))
        for report in reports
        if report.get("duration_s") is not None or report.get("elapsed_s") is not None
    ]
    merged_failures: Counter[str] = Counter()
    for report in reports:
        merged_failures.update(failure_types(report))
    return {
        "suite": suite,
        "repeats": len(reports),
        "score_mean": round(sum(item["score"] for item in scores) / len(scores), 3) if scores else None,
        "score_p95": percentile((item["score"] for item in scores), 0.95),
        "solve_rate_mean": round(sum(item["solve_rate"] for item in scores) / len(scores), 4) if scores else None,
        "duration_p50_s": percentile(durations, 0.50),
        "duration_p95_s": percentile(durations, 0.95),
        "run_scores": scores,
        "failure_types": dict(sorted(merged_failures.items())),
    }


def load_reports(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for path in paths:
        report_path = Path(path)
        if report_path.is_dir():
            report_path = report_path / "report.json"
        reports.append(json.loads(report_path.read_text(encoding="utf-8")))
    return reports

