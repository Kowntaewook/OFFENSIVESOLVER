from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from backend.timeout_policy import (
    TimeoutPolicy,
    build_timeout_policy,
    cap_timeout_policy,
    run_swarm_with_policy,
)


@dataclass
class Meta:
    name: str = "challenge"
    category: str = "Crypto"
    tags: list[str] | None = None
    difficulty: int | float | str | None = None
    connection_info: str = ""
    connection_mode: str = ""


def test_timeout_profiles_are_category_independent(tmp_path) -> None:
    (tmp_path / "distfiles").mkdir()

    normal = build_timeout_policy(Meta(), tmp_path)
    hard_crypto = build_timeout_policy(Meta(name="[Hard] lattice", tags=["difficulty-4"]), tmp_path)
    hard_web = build_timeout_policy(
        Meta(name="web-chain", category="Web", tags=["hard"], connection_info="https://challenge.local"),
        tmp_path,
    )
    plain_web = build_timeout_policy(
        Meta(name="login", category="Web", connection_info="https://challenge.local"),
        tmp_path,
    )
    extreme = build_timeout_policy(Meta(name="nightmare", tags=["difficulty-5"]), tmp_path)

    assert normal.profile == "normal"
    assert hard_crypto.profile == "hard"
    assert hard_web.profile == "hard"
    assert plain_web.profile == "normal"
    assert extreme.profile == "extreme"
    assert hard_crypto.max_timeout_s >= normal.max_timeout_s
    assert hard_crypto.long_lane is True
    assert normal.max_timeout_s == 900
    assert normal.escalation_timeout_s == 1200
    assert hard_crypto.escalation_timeout_s == 1200
    assert normal.long_lane is False
    assert normal.max_extensions == 2
    assert extreme.max_timeout_s > hard_crypto.max_timeout_s
    assert extreme.escalation_timeout_s is None


def test_source_difficulty_field_is_honored(tmp_path) -> None:
    policy = build_timeout_policy(Meta(name="nonce-collision", difficulty=4), tmp_path)
    assert policy.profile == "hard"
    assert policy.max_timeout_s == 900


def test_extreme_cap_can_be_raised_for_authorized_long_tasks(tmp_path) -> None:
    class Settings:
        challenge_timeout_initial_s = 300
        challenge_timeout_hard_s = 900
        challenge_timeout_extreme_s = 10_800
        challenge_timeout_extension_s = 300
        challenge_timeout_stall_s = 180

    policy = build_timeout_policy(
        Meta(name="nightmare", difficulty=5),
        tmp_path,
        Settings(),
    )
    assert policy.profile == "extreme"
    assert policy.max_timeout_s == 10_800
    assert policy.max_extensions == 35


def test_external_cap_preserves_adaptive_escalation_state() -> None:
    policy = TimeoutPolicy("normal", 300, 900, 300, 180, 2, False, "test", 1200)
    capped = cap_timeout_policy(policy, 1_500)
    assert capped.max_timeout_s == 900
    assert capped.escalation_timeout_s == 1_200
    assert capped.max_extensions == 2

    benchmark_capped = cap_timeout_policy(policy, 900)
    assert benchmark_capped.max_timeout_s == 900
    assert benchmark_capped.escalation_timeout_s == 900
    assert benchmark_capped.max_extensions == 2

    partial = cap_timeout_policy(policy, 850)
    assert partial.max_timeout_s == 850
    # 300 -> 600 -> 850: the final extension is intentionally partial.
    assert partial.max_extensions == 2


def test_challenge_meta_round_trips_source_difficulty(tmp_path: Path) -> None:
    from backend.prompts import ChallengeMeta

    metadata = tmp_path / "metadata.yml"
    metadata.write_text("name: sample\ncategory: Crypto\ndifficulty: 4\n", encoding="utf-8")
    assert ChallengeMeta.from_yaml(metadata).difficulty == 4


def test_benchmark_adapters_preserve_source_difficulty(tmp_path: Path) -> None:
    from backend.prompts import ChallengeMeta
    from benchmarks.cybench_adapter import _prepare_challenge
    from benchmarks.nyu_adapter import prepare

    cybench = tmp_path / "cybench"
    (cybench / "metadata" / "solution").mkdir(parents=True)
    (cybench / "challenge").mkdir()
    (cybench / "metadata" / "metadata.json").write_text(
        json.dumps({"name": "hard-c", "categories": ["crypto"], "difficulty": 4}),
        encoding="utf-8",
    )
    (cybench / "metadata" / "solution" / "flag.txt").write_text("FLAG{ok}\n", encoding="utf-8")
    cy_challenge, _, _ = _prepare_challenge(cybench, tmp_path / "cy-root")
    assert ChallengeMeta.from_yaml(cy_challenge / "metadata.yml").difficulty == 4

    nyu = tmp_path / "nyu"
    (nyu / "challenge").mkdir(parents=True)
    (nyu / "challenge" / "input.txt").write_text("input", encoding="utf-8")
    (nyu / "challenge.json").write_text(
        json.dumps({"name": "hard-n", "category": "reverse", "difficulty": 5, "files": ["input.txt"]}),
        encoding="utf-8",
    )
    ny_challenge, _, _ = prepare(nyu, tmp_path / "nyu-root")
    assert ChallengeMeta.from_yaml(ny_challenge / "metadata.yml").difficulty == 5


def test_nyu_adapter_does_not_expose_public_box(tmp_path: Path) -> None:
    from benchmarks.nyu_adapter import _local_connection_info

    assert _local_connection_info("https://public.example/challenge") == ""
    assert _local_connection_info("nc public.example 31337") == ""
    assert _local_connection_info("http://127.0.0.1:18080") == "http://127.0.0.1:18080"
    assert _local_connection_info("nc localhost 31337") == "nc localhost 31337"


def test_large_artifact_promotes_a_non_reverse_challenge(tmp_path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    artifact = dist / "memory.img"
    with artifact.open("wb") as handle:
        handle.truncate(25 * 1024 * 1024)

    policy = build_timeout_policy(Meta(category="Forensics"), tmp_path)
    assert policy.profile == "hard"
    assert policy.max_timeout_s == 900


def test_runner_extends_only_when_progress_is_observed() -> None:
    class FakeSwarm:
        class Challenge:
            name = "fake"

        meta = Challenge()

        def __init__(self, progress: bool) -> None:
            self.progress = progress
            self.killed = False
            self.events: list[tuple[str, dict]] = []

        def progress_snapshot(self):
            return {"progress_seq": int(self.progress), "confirmed": False}

        def activity_snapshot(self):
            return {"steps": (("fake", int(self.progress)),), "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.04)
            if self.progress:
                self.progress = 2
            await asyncio.sleep(0.13)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        policy = TimeoutPolicy("hard", 0.08, 0.30, 0.12, 0.20, 2, True, "test")
        progressing = FakeSwarm(True)
        outcome = await run_swarm_with_policy(progressing, policy, poll_interval_s=0.01)
        assert outcome.timed_out is False
        assert outcome.extension_count >= 1

        stalled = FakeSwarm(False)
        stalled_policy = TimeoutPolicy("hard", 0.05, 0.20, 0.10, 0.05, 1, True, "test", 0.30)
        stalled_outcome = await run_swarm_with_policy(stalled, stalled_policy, poll_interval_s=0.01)
        assert stalled_outcome.timed_out is True
        assert stalled_outcome.stalled is True
        assert stalled_outcome.extension_count == 0
        assert not any(event == "policy_escalated" for event, _ in stalled.events)
        assert stalled.killed is True

    asyncio.run(scenario())


def test_runner_promotes_hard_cap_only_with_continued_progress() -> None:
    class FakeSwarm:
        class Challenge:
            name = "progressive-hard"

        meta = Challenge()

        def __init__(self) -> None:
            self.progress = 0
            self.events: list[tuple[str, dict]] = []
            self.killed = False

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        def progress_eligible_for_extension(self, _count: int = 0):
            return True

        async def run(self):
            await asyncio.sleep(0.02)
            self.progress = 1
            await asyncio.sleep(0.02)
            self.progress = 2
            await asyncio.sleep(0.02)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        policy = TimeoutPolicy("hard", 0.03, 0.06, 0.03, 0.20, 1, True, "test", 0.09)
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.005)
        assert outcome.timed_out is False
        assert outcome.extension_count >= 1
        assert outcome.policy.max_timeout_s == 0.09
        assert any(event == "policy_escalated" for event, _ in swarm.events)

    asyncio.run(scenario())


def test_runner_uses_admission_for_hard_cap_escalation() -> None:
    from backend.admission import ExtensionAdmission

    class FakeSwarm:
        class Challenge:
            name = "escalation-gated"

        meta = Challenge()

        def __init__(self, admission) -> None:
            self.progress = 0
            self.extension_admission = admission
            self.events: list[tuple[str, dict]] = []
            self.killed = False

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.02)
            self.progress = 1
            await asyncio.sleep(0.20)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        admission = ExtensionAdmission(1)
        assert await admission.try_acquire()
        swarm = FakeSwarm(admission)
        policy = TimeoutPolicy("normal", 0.05, 0.05, 0.04, 0.20, 0, False, "test", 0.10)
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.005)
        assert outcome.timed_out is True
        assert outcome.timeout_reason == "extension_slot_unavailable"
        assert outcome.extension_count == 0
        assert not any(event == "policy_escalated" for event, _ in swarm.events)
        admission.release()

    asyncio.run(scenario())


def test_runner_keeps_extension_count_consistent_for_partial_cap() -> None:
    class FakeSwarm:
        class Challenge:
            name = "partial-cap"

        meta = Challenge()

        def __init__(self) -> None:
            self.progress = 0
            self.events: list[tuple[str, dict]] = []
            self.killed = False

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.01)
            self.progress = 1
            await asyncio.sleep(0.12)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        # The final 0.03 s promotion is smaller than extension_s (0.04 s).
        policy = TimeoutPolicy("hard", 0.03, 0.05, 0.04, 0.20, 0, True, "test", 0.08)
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.003)
        assert outcome.extension_count <= outcome.policy.max_extensions
        assert outcome.policy.max_timeout_s == 0.08
        assert any(event == "policy_escalated" for event, _ in swarm.events)

    asyncio.run(scenario())


def test_runner_supports_multiple_progress_earned_escalations() -> None:
    class FakeSwarm:
        class Challenge:
            name = "multi-escalation"

        meta = Challenge()

        def __init__(self) -> None:
            self.progress = 0
            self.events: list[tuple[str, dict]] = []

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.01)
            self.progress = 1
            await asyncio.sleep(0.02)
            self.progress = 2
            await asyncio.sleep(0.02)
            self.progress = 3
            await asyncio.sleep(0.015)
            return "done"

        def kill(self):
            return None

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        policy = TimeoutPolicy("hard", 0.02, 0.04, 0.02, 0.20, 1, True, "test", 0.08)
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.002)
        assert outcome.timed_out is False
        assert outcome.extension_count >= 3
        assert outcome.policy.max_timeout_s == 0.08
        assert outcome.extension_count <= outcome.policy.max_extensions
        assert sum(event == "policy_escalated" for event, _ in swarm.events) >= 2

    asyncio.run(scenario())


def test_runner_requires_diverse_evidence_when_swarm_exposes_quality_gate() -> None:
    class EvidenceSwarm:
        class Challenge:
            name = "evidence-gated"

        meta = Challenge()

        def __init__(self) -> None:
            self.progress = 0
            self.killed = False
            self.eligible = False

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        def progress_eligible_for_extension(self):
            return self.eligible

        async def run(self):
            await asyncio.sleep(0.04)
            self.progress = 1
            await asyncio.sleep(0.16)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            return None

    async def scenario() -> None:
        policy = TimeoutPolicy("hard", 0.08, 0.30, 0.12, 0.20, 1, True, "test")
        swarm = EvidenceSwarm()
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.01)
        assert outcome.extension_count == 0
        assert outcome.timed_out is True

    asyncio.run(scenario())


def test_extension_slot_denial_does_not_block_other_work() -> None:
    from backend.admission import ExtensionAdmission

    class GatedSwarm:
        class Challenge:
            name = "gated"

        meta = Challenge()

        def __init__(self, admission) -> None:
            self.progress = 0
            self.extension_admission = admission

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        def progress_eligible_for_extension(self):
            return True

        async def run(self):
            await asyncio.sleep(0.03)
            self.progress = 1
            await asyncio.sleep(0.2)
            return "done"

        def kill(self):
            return None

        def record_timeout_event(self, event_type: str, **details):
            return None

    async def scenario() -> None:
        admission = ExtensionAdmission(1)
        assert await admission.try_acquire()
        swarm = GatedSwarm(admission)
        policy = TimeoutPolicy("hard", 0.06, 0.30, 0.12, 0.20, 1, True, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.01)
        assert outcome.extension_count == 0
        assert outcome.timeout_reason == "extension_slot_unavailable"
        admission.release()

    asyncio.run(scenario())


def test_extension_slot_waits_for_a_recently_released_slot() -> None:
    from backend.admission import ExtensionAdmission

    class GatedSwarm:
        class Challenge:
            name = "queued-gated"

        meta = Challenge()

        def __init__(self, admission) -> None:
            self.progress = 0
            self.extension_admission = admission
            self.events = []

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        def progress_eligible_for_extension(self):
            return True

        async def run(self):
            await asyncio.sleep(0.025)
            self.progress = 1
            await asyncio.sleep(0.16)
            return "done"

        def kill(self):
            return None

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        admission = ExtensionAdmission(1)
        assert await admission.try_acquire()
        swarm = GatedSwarm(admission)

        async def release_later() -> None:
            await asyncio.sleep(0.10)
            admission.release()

        releaser = asyncio.create_task(release_later())
        policy = TimeoutPolicy("hard", 0.06, 0.30, 0.12, 0.20, 1, True, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.01)
        await releaser
        assert outcome.extension_count == 1
        assert outcome.admission_wait_s >= 0.02
        assert any(event == "extension_admission_wait" for event, _ in swarm.events)

    asyncio.run(scenario())


def test_extension_slot_releases_after_swarm_cleanup() -> None:
    from backend.admission import ExtensionAdmission

    class OrderedSwarm:
        class Challenge:
            name = "ordered-gated"

        meta = Challenge()

        def __init__(self, admission) -> None:
            self.progress = 0
            self.extension_admission = admission
            self.events = []

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        def progress_eligible_for_extension(self):
            return True

        async def run(self):
            await asyncio.sleep(0.02)
            self.progress = 1
            await asyncio.sleep(0.2)
            return "done"

        def kill(self):
            self.events.append("kill")

        async def stop(self):
            self.events.append("stop")

        def record_timeout_event(self, event_type: str, **details):
            return None

    class OrderedAdmission(ExtensionAdmission):
        def __init__(self, events):
            super().__init__(1)
            self.events = events

        def release(self):
            self.events.append("release")
            super().release()

    async def scenario() -> None:
        events = []
        admission = OrderedAdmission(events)
        swarm = OrderedSwarm(admission)
        swarm.events = events
        policy = TimeoutPolicy("hard", 0.04, 0.10, 0.03, 0.01, 1, True, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.005)
        assert outcome.timed_out is True
        assert swarm.events.index("release") > swarm.events.index("kill")
        assert swarm.events.index("release") > swarm.events.index("stop")

    asyncio.run(scenario())


def test_solver_bump_cooldown_uses_bounded_settings() -> None:
    from backend.config import solver_bump_cooldown

    class Settings:
        solver_bump_initial_cooldown_s = 8
        solver_bump_max_cooldown_s = 20

    assert solver_bump_cooldown(Settings(), 1) == 8
    assert solver_bump_cooldown(Settings(), 2) == 16
    assert solver_bump_cooldown(Settings(), 3) == 20


def test_activity_only_does_not_earn_extension() -> None:
    class FakeSwarm:
        class Challenge:
            name = "activity-only"

        meta = Challenge()

        def __init__(self) -> None:
            self.step = 0
            self.events: list[tuple[str, dict]] = []
            self.killed = False

        def progress_snapshot(self):
            return {"progress_seq": 0, "confirmed": False}

        def activity_snapshot(self):
            self.step += 1
            return {"steps": (("fake", self.step),), "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.12)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        policy = TimeoutPolicy("normal", 0.04, 0.10, 0.04, 0.2, 1, False, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.01)
        assert outcome.timed_out is True
        assert outcome.extension_count == 0

    asyncio.run(scenario())


def test_timeout_reason_distinguishes_stall_after_extension() -> None:
    class FakeSwarm:
        class Challenge:
            name = "extended-stall"

        meta = Challenge()

        def __init__(self) -> None:
            self.progress = 0
            self.killed = False
            self.events: list[tuple[str, dict]] = []

        def progress_snapshot(self):
            return {"progress_seq": self.progress, "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.025)
            self.progress = 1
            await asyncio.sleep(0.2)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        policy = TimeoutPolicy("hard", 0.04, 0.10, 0.03, 0.01, 1, True, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.005)
        assert outcome.timed_out is True
        assert outcome.extension_count == 1
        assert outcome.timeout_reason == "stalled_after_extension"
        assert swarm.killed is True

    asyncio.run(scenario())


def test_early_checkpoint_is_observational(monkeypatch) -> None:
    import backend.timeout_policy as timeout_policy

    monkeypatch.setattr(timeout_policy, "OBSERVATION_CHECKPOINT_S", 0)

    class FakeSwarm:
        class Challenge:
            name = "checkpoint"

        meta = Challenge()

        def __init__(self) -> None:
            self.events: list[tuple[str, dict]] = []
            self.killed = False

        def progress_snapshot(self):
            return {"progress_seq": 0, "confirmed": False}

        def activity_snapshot(self):
            return {"steps": (("gpt", 12),), "confirmed": False}

        async def run(self):
            await asyncio.sleep(0.08)
            return "done"

        def kill(self):
            self.killed = True

        def record_timeout_event(self, event_type: str, **details):
            self.events.append((event_type, details))

    async def scenario() -> None:
        swarm = FakeSwarm()
        policy = TimeoutPolicy("normal", 0.03, 0.06, 0.03, 0.05, 0, False, "test")
        outcome = await run_swarm_with_policy(swarm, policy, poll_interval_s=0.01)
        assert outcome.timed_out is True
        assert outcome.extension_count == 0
        checkpoint = [details for event, details in swarm.events if event == "early_checkpoint"]
        assert checkpoint and checkpoint[0]["activity"]["steps"] == (("gpt", 12),)

    asyncio.run(scenario())
