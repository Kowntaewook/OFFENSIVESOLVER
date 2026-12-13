#!/usr/bin/env python3
"""Aggregate repeated OFFENSIVESOLVER reports into JSON and Markdown."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scoring import aggregate_reports, load_reports


def _fmt(value: Any, suffix: str = "") -> str:
    return "—" if value is None else f"{value}{suffix}"


def render(summary: dict[str, Any]) -> str:
    lines = [
        f"# OFFENSIVESOLVER 회귀 평가 · {summary['suite']}",
        "",
        f"- 반복 횟수: {summary['repeats']}회",
        f"- 평균 점수: **{_fmt(summary['score_mean'])}/100**",
        f"- 점수 p95: {_fmt(summary['score_p95'])}/100",
        f"- 평균 해결률: {_fmt(round(summary['solve_rate_mean'] * 100, 2) if summary['solve_rate_mean'] is not None else None, '%')}",
        f"- 전체 실행 시간 p50/p95: {_fmt(summary['duration_p50_s'], '초')} / {_fmt(summary['duration_p95_s'], '초')}",
        "",
        "## 실행별 점수",
        "",
        "| 실행 | 점수 | 해결률 | 공개→승인 p50 | 공개→승인 p95 | fallback 없는 승인 | 신뢰성 | 롸업 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for index, item in enumerate(summary["run_scores"], 1):
        lines.append(
            f"| {index} | {item['score']} | {item['solve_rate'] * 100:.2f}% | "
            f"{_fmt(item['p50_s'], '초')} | {_fmt(item['p95_s'], '초')} | "
            f"{item['fallback_free_rate'] * 100:.2f}% | {item['reliability'] * 100:.2f}% | "
            f"{item['writeup_rate'] * 100:.2f}% |"
        )
    lines += ["", "## 실패 유형 누계", ""]
    if summary["failure_types"]:
        lines.append("| 유형 | 횟수 |\n|---|---:|")
        lines.extend(f"| {key} | {value} |" for key, value in summary["failure_types"].items())
    else:
        lines.append("실패 유형이 기록되지 않았습니다.")
    lines += [
        "",
        "이 점수는 OFFENSIVESOLVER의 회귀 추적용 운영 점수입니다. 공식 NYU CTF Bench 또는 Cybench 순위 점수가 아닙니다.",
        "가중치: 해결률 60점, p95 지연 20점, fallback 없는 승인 10점, 실패 없는 신뢰성 5점, 롸업 완료 5점.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", required=True)
    parser.add_argument("--report", action="append", required=True, help="report.json 또는 report 디렉터리")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--p95-budget-s", type=float, default=300.0)
    args = parser.parse_args()
    reports = load_reports(args.report)
    summary = aggregate_reports(reports, suite=args.suite, p95_budget_s=args.p95_budget_s)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "SUMMARY.md").write_text(render(summary), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
