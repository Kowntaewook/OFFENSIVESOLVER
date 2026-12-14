from __future__ import annotations

import json
import asyncio
from pathlib import Path

import pytest

from benchmarks.nyu_suite import discover_tasks, run_suite
from benchmarks.nyu_adapter import classify_run_status, run_once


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

    _write_task(tmp_path, "reverse-one", "rev")
    assert [path.name for path in discover_tasks(tmp_path, ["Reverse"])] == ["reverse-one"]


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


def test_nyu_missing_declared_file_is_invalid_input(tmp_path: Path) -> None:
    task = tmp_path / "missing-artifact"
    task.mkdir()
    (task / "challenge.json").write_text(
        json.dumps({
            "name": "missing-artifact",
            "category": "rev",
            "files": ["does-not-exist.bin"],
            "flag": "FLAG{never-run}",
        }),
        encoding="utf-8",
    )

    report = asyncio.run(run_once(task, ["codex/gpt-daybreak-blue-latest", "codex/gpt-6-luna"], 1))
    assert report["status"] == "invalid_input"
    assert report["invalid_files"] == ["does-not-exist.bin"]


def test_nyu_rev_category_is_normalized_for_specialized_prompts(tmp_path: Path) -> None:
    task = tmp_path / "reverse-task"
    task.mkdir()
    (task / "challenge.json").write_text(
        json.dumps({
            "name": "reverse-task",
            "category": "rev",
            "files": [],
            "flag": "FLAG{test}",
        }),
        encoding="utf-8",
    )

    from benchmarks.nyu_adapter import prepare
    from backend.prompts import ChallengeMeta, build_prompt

    challenge, _, _ = prepare(task, tmp_path / "prepared")
    meta = ChallengeMeta.from_yaml(challenge / "metadata.yml")
    prompt = build_prompt(meta, str(challenge))
    assert meta.category == "Reverse"
    assert "Work bottom-up from high-value clues" in prompt


def test_nyu_batch_counts_task_exceptions_as_errors(monkeypatch, tmp_path: Path) -> None:
    pytest.importorskip("aiodocker")
    import backend.sandbox
    import benchmarks.nyu_suite as suite

    good = tmp_path / "good"
    broken = tmp_path / "broken"
    good.mkdir()
    broken.mkdir()

    async def no_cleanup(*, protect_running: bool = False) -> None:
        assert protect_running is True

    async def fake_run_once(task_dir, *_args, **_kwargs):
        if task_dir.name == "broken":
            raise RuntimeError("fixture crashed")
        return {"accepted": True, "run_status": "accepted", "timed_out": False}

    monkeypatch.setattr(backend.sandbox, "cleanup_orphan_containers", no_cleanup)
    monkeypatch.setattr(suite, "run_once", fake_run_once)

    report = asyncio.run(run_suite([good, broken], ["codex/gpt-6-luna"], 900, 2))
    assert report["accepted_count"] == 1
    assert report["eligible_count"] == 2
    assert report["error_count"] == 1
    assert report["solve_rate"] == 0.5
    broken_report = next(item for item in report["tasks"] if item["task"] == "broken")
    assert broken_report["run_status"] == "error"


def test_nyu_classifies_solver_error_status_as_error() -> None:
    assert classify_run_status(
        accepted=False,
        timed_out=False,
        solver_statuses={"codex/gpt-6-luna": "error"},
        solver_errors={},
    ) == "error"
    assert classify_run_status(
        accepted=False,
        timed_out=False,
        solver_statuses={"codex/gpt-6-luna": "gave_up"},
        solver_errors={},
    ) == "no_flag"
