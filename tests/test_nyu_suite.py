from __future__ import annotations

import json
import asyncio
from pathlib import Path

from benchmarks.nyu_suite import discover_tasks
from benchmarks.nyu_adapter import run_once


def _write_task(root: Path, name: str, category: str) -> None:
    task = root / name
    task.mkdir(parents=True)
    (task / "challenge.json").write_text(
        json.dumps({"name": name, "category": category, "files": [], "flag": "FLAG{test}"}),
        encoding="utf-8",
    )


def test_discover_tasks_is_deterministic_and_category_filtered(tmp_path: Path) -> None:
    _write_task(tmp_path, "web-two", "web")
    _write_task(tmp_path, "crypto-one", "crypto")
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "challenge.json").write_text("not json", encoding="utf-8")

    assert [path.name for path in discover_tasks(tmp_path)] == ["crypto-one", "web-two"]
    assert [path.name for path in discover_tasks(tmp_path, ["WEB"])] == ["web-two"]


def test_nyu_public_box_is_reported_as_skipped(tmp_path: Path) -> None:
    task = tmp_path / "public-web"
    task.mkdir()
    (task / "challenge.json").write_text(
        json.dumps({
            "name": "public-web",
            "category": "web",
            "box": "web.example.invalid",
            "files": [],
            "flag": "FLAG{never_sent}",
        }),
        encoding="utf-8",
    )
    report = asyncio.run(run_once(task, "codex/gpt-daybreak-blue-latest", 1))
    assert report["status"] == "skipped"
    assert report["skip_reason"] == "public_endpoint"

    (task / "challenge.json").write_text(
        json.dumps({
            "name": "local-box-without-fixture",
            "category": "web",
            "box": "http://127.0.0.1:18080",
            "files": [],
            "flag": "FLAG{never_sent}",
        }),
        encoding="utf-8",
    )
    local_report = asyncio.run(run_once(task, "codex/gpt-daybreak-blue-latest", 1))
    assert local_report["skip_reason"] == "service_fixture_required"
