#!/usr/bin/env python3
"""Derive a category slice from a completed local E2E report.

The slice is not a new benchmark run; it preserves the same run identity and
is used to inspect the high-difficulty Web/Pwn/Reverse subset already present
in the 18-challenge CCE execution.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--category", action="append", required=True)
    args = parser.parse_args()
    report = json.loads(args.input.read_text(encoding="utf-8"))
    wanted = {item.casefold() for item in args.category}
    rows = [row for row in report.get("rows", []) if str(row.get("category", "")).casefold() in wanted]
    latencies = [float(row["publish_to_accept_s"]) for row in rows if row.get("publish_to_accept_s") is not None]
    sliced = dict(report)
    sliced["suite"] = "high-difficulty-local-derived"
    sliced["source_run_id"] = report.get("run_id")
    sliced["categories"] = sorted(wanted)
    sliced["rows"] = rows
    sliced["challenge_count"] = len(rows)
    sliced["accepted_count"] = sum(row.get("result") == "accepted" for row in rows)
    sliced["attempt_count"] = sum(int(row.get("attempt_count") or 0) for row in rows)
    sliced["duration_s"] = max(latencies, default=0.0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(sliced, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "rows": len(rows), "accepted": sliced["accepted_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
