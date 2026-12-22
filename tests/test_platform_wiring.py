from __future__ import annotations

import asyncio

from click.testing import CliRunner

from backend.agents import coordinator_core
from backend.agents.coordinator_loop import build_deps
from backend.config import Settings
from backend.cost_tracker import CostTracker
from backend.ctfd import CTFdClient
from backend.deps import CoordinatorDeps
from backend.prompts import ChallengeMeta
from backend.solver_base import SolverResult
from backend.timeout_policy import SwarmRunOutcome


def test_build_deps_keeps_the_cli_ctfd_fallback(tmp_path) -> None:
    platform, _cost_tracker, deps = build_deps(
        Settings(_env_file=None),
        model_specs=["codex/gpt-6-luna"],
        challenges_root=str(tmp_path),
    )

    assert isinstance(platform, CTFdClient)
    assert deps.ctfd is platform


def test_local_single_challenge_dry_run_skips_platform_probe(monkeypatch, tmp_path) -> None:
    from backend import cli

    calls: list[tuple] = []

    async def fail_if_detected(_url: str):
        raise AssertionError("offline local dry runs must not probe a competition URL")

    async def fake_single(*args):
        calls.append(args)

    monkeypatch.setattr(cli, "detect_platform", fail_if_detected)
    monkeypatch.setattr(cli, "_run_single", fake_single)
    result = CliRunner().invoke(
        cli.main,
        ["--challenge", str(tmp_path), "--no-submit", "--models", "codex/gpt-6-luna"],
    )

    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert calls[0][1] == str(tmp_path)
    assert calls[0][3] is True


def test_coordinator_persists_no_flag_result(monkeypatch, tmp_path) -> None:
    async def scenario() -> None:
        challenge_dir = tmp_path / "challenge"
        challenge_dir.mkdir()
        result = SolverResult(
            flag=None,
            status="gave_up",
            findings_summary="No candidate flag found",
            step_count=2,
            cost_usd=0,
            log_path="",
        )

        class FakeSwarm:
            def __init__(self, **_kwargs) -> None:
                self.cancel_event = asyncio.Event()
                self.solvers = {}
                self.last_results = {"codex/gpt-6-luna": result}
                self._timeout_events = []

        async def finish_without_flag(swarm, policy):
            return SwarmRunOutcome(
                result=next(iter(swarm.last_results.values())),
                elapsed_s=0.1,
                timed_out=False,
                stalled=False,
                timeout_reason=None,
                extension_count=0,
                policy=policy,
            )

        monkeypatch.setattr("backend.agents.swarm.ChallengeSwarm", FakeSwarm)
        monkeypatch.setattr(coordinator_core, "run_swarm_with_policy", finish_without_flag)
        deps = CoordinatorDeps(
            ctfd=object(),
            cost_tracker=CostTracker(),
            settings=Settings(_env_file=None),
            model_specs=["codex/gpt-6-luna"],
            challenge_dirs={"sample": str(challenge_dir)},
            challenge_metas={"sample": ChallengeMeta(name="sample", category="Crypto")},
        )

        await coordinator_core.do_spawn_swarm(deps, "sample")
        await deps.swarm_tasks["sample"]
        assert deps.results["sample"]["status"] == "no_flag"
        assert deps.results["sample"]["solver_statuses"] == {"codex/gpt-6-luna": "gave_up"}

    asyncio.run(scenario())


def test_cli_infers_adapter_auth_mode_and_filters_fields() -> None:
    from backend.cli import _resolve_platform_auth
    from backend.platforms.base import PlatformDetection

    detection = PlatformDetection(
        "dreamhack",
        "DreamHack",
        "https://dreamhack.io/ctf/874",
        True,
        "event confirmed",
        ("login", "session"),
        ("list", "submit"),
        {
            "login": [
                {"key": "username", "label": "Email", "type": "email", "required": True},
                {"key": "password", "label": "Password", "type": "password", "required": True},
            ],
            "session": [
                {"key": "sessionid", "label": "Session", "type": "password", "required": True},
                {"key": "csrf_token", "label": "CSRF", "type": "password", "required": True},
            ],
        },
    )
    mode, auth = _resolve_platform_auth(detection, {
        "username": "solver@example.org",
        "password": "account-secret",
        "sessionid": "session-secret",
        "csrf_token": "csrf-secret",
    })

    assert mode == "login"
    assert auth == {"username": "solver@example.org", "password": "account-secret"}


def test_platform_detection_reports_saved_auth_only_for_matching_scope(monkeypatch) -> None:
    from backend import webapp
    from backend.platforms.auth import platform_credential_scope
    from backend.platforms.base import PlatformDetection

    url = "https://dreamhack.io/ctf/874"
    scope = platform_credential_scope(url, "dreamhack", "https://dreamhack.io")
    monkeypatch.setattr(webapp.runtime, "runner_task", None)
    monkeypatch.setattr(webapp.runtime, "config", {
        "ctfd_url": url,
        "platform_id": "dreamhack",
        "platform_credential_scope": scope,
        "platform_auth": {"username": "solver@example.org", "password": "secret", "sessionid": "stale-session"},
    })

    async def scenario() -> None:
        async def fake_detect(_url: str):
            if _url != url:
                return PlatformDetection("unknown", "Unknown", _url, False, "not supported")
            return PlatformDetection(
                "dreamhack", "DreamHack", url, True, "detected", ("login", "session"), ("list",),
                {
                    "login": [{"key": "username"}, {"key": "password"}],
                    "session": [{"key": "sessionid"}],
                },
                credential_scope="https://dreamhack.io",
            )

        monkeypatch.setattr(webapp, "detect_platform", fake_detect)
        matching = await webapp.detect_platform_route(webapp.PlatformDetectInput(url=url))
        stale = await webapp.detect_platform_route(webapp.PlatformDetectInput(url="https://other.example/ctf/874"))
        assert matching["saved_auth_keys"] == ["password", "username"]
        assert stale["saved_auth_keys"] == []

    asyncio.run(scenario())


def test_detection_does_not_expose_ctfd_auth_to_plugin_on_same_url(monkeypatch) -> None:
    from backend import webapp
    from backend.platforms.auth import platform_credential_scope
    from backend.platforms.base import PlatformDetection

    url = "https://ctf.example.org/ctfd/challenges"
    ctfd_scope = platform_credential_scope(url, "ctfd", "https://ctf.example.org/ctfd")
    monkeypatch.setattr(webapp.runtime, "runner_task", None)
    monkeypatch.setattr(webapp.runtime, "config", {
        "ctfd_url": url,
        "platform_id": "ctfd",
        "platform_credential_scope": ctfd_scope,
        "ctfd_auth_mode": "login",
        "platform_auth": {"username": "ctfd-user", "password": "ctfd-secret"},
    })

    async def scenario() -> None:
        async def plugin_detect(_url: str):
            return PlatformDetection(
                "custom_ctf", "Custom CTF", url, True, "plugin match", ("login",), ("list",),
                {"login": [{"key": "username"}, {"key": "password"}]},
            )

        monkeypatch.setattr(webapp, "detect_platform", plugin_detect)
        result = await webapp.detect_platform_route(webapp.PlatformDetectInput(url=url))
        assert result["platform_id"] == "custom_ctf"
        assert result["saved_auth_keys"] == []

    asyncio.run(scenario())


def test_settings_endpoint_rejects_unverified_platform_credentials(monkeypatch) -> None:
    from fastapi import HTTPException

    from backend import webapp

    monkeypatch.setattr(webapp.runtime, "runner_task", None)
    original = webapp.runtime.config.copy()

    async def scenario() -> None:
        try:
            await webapp.set_config(webapp.ConfigInput(platform_auth={"password": "secret"}))
        except HTTPException as exc:
            assert exc.status_code == 400
            assert "validate and save" in exc.detail
        else:
            raise AssertionError("unverified platform credentials must use the connect flow")

    asyncio.run(scenario())
    assert webapp.runtime.config == original


def test_changing_auth_mode_in_settings_clears_old_mode_credentials(monkeypatch) -> None:
    from backend import webapp
    from backend.platforms.auth import platform_credential_scope

    url = "https://dreamhack.io/ctf/874"
    monkeypatch.setattr(webapp.runtime, "runner_task", None)
    monkeypatch.setattr(webapp.runtime, "config", {
        "ctfd_url": url,
        "ctfd_auth_mode": "login",
        "platform_id": "dreamhack",
        "platform_credential_scope": platform_credential_scope(url, "dreamhack", "https://dreamhack.io"),
        "platform_auth_scope": platform_credential_scope(url, "dreamhack", "https://dreamhack.io"),
        "platform_auth": {"username": "solver@example.org", "password": "secret"},
    })
    monkeypatch.setattr(webapp.runtime, "_save_config", lambda: None)

    async def scenario() -> None:
        await webapp.set_config(webapp.ConfigInput(ctfd_auth_mode="session"))

    asyncio.run(scenario())
    assert webapp.runtime.config["ctfd_auth_mode"] == "session"
    assert webapp.runtime.config["platform_auth"] == {}
    assert webapp.runtime.config["platform_auth_scope"] == ""
