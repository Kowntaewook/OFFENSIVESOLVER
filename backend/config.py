"""Pydantic Settings — credentials from .env file + environment variables."""

from __future__ import annotations

from typing import Any

from pydantic_settings import BaseSettings
from pydantic import Field


def solver_bump_cooldown(settings: object, bump_count: int) -> float:
    """Return the bounded pause before a model bump."""
    count = max(1, int(bump_count))
    initial = max(0.0, float(getattr(settings, "solver_bump_initial_cooldown_s", 8.0)))
    maximum = max(initial, float(getattr(settings, "solver_bump_max_cooldown_s", 45.0)))
    return min(initial * count, maximum)


class Settings(BaseSettings):
    # CTFd
    ctfd_url: str = "http://localhost:8000"
    ctfd_user: str = ""
    ctfd_pass: str = ""
    ctfd_token: str = ""

    # API Keys
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_api_key: str = "ollama"
    gemini_api_key: str = ""

    # Provider-specific (optional, for Bedrock/Azure/Zen fallback)
    aws_region: str = "us-east-1"
    aws_bearer_token: str = ""
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    opencode_zen_api_key: str = ""

    # Infra
    # Auto chooses a locally prepared capability image per challenge.  Explicit
    # image names remain supported for controlled benchmarks and debugging.
    sandbox_image: str = "auto"
    trace_dir: str = "logs"
    max_concurrent_challenges: int = 12
    max_attempts_per_challenge: int = 3
    container_memory_limit: str = "4g"
    poll_interval_s: float = 1.5
    # Codex app-server token usage is cumulative. Compact non-interactive
    # threads periodically so long traces do not replay indefinitely.
    context_compaction_threshold_tokens: int = 256_000
    # Bound one model turn so a pathological tool loop cannot consume an
    # entire context window before the coordinator gets a chance to bump it.
    max_tool_steps_per_turn: int = 48
    # Keep solver bumps responsive without allowing an unbounded retry loop.
    # The previous hard-coded 30/60/90-second pauses dominated long-tail
    # latency when a model returned a bounded GAVE_UP result.
    solver_bump_initial_cooldown_s: float = 8.0
    solver_bump_max_cooldown_s: float = 45.0
    # A repeated provider/tool error is not the same as a clean GAVE_UP. Keep
    # one bounded retry for transient failures, then stop the lane instead of
    # spending another full model turn in the long tail.
    solver_max_consecutive_errors: int = 2

    # Challenge-level adaptive wall-clock budgets.  These are shared by all
    # models in a swarm, including a safety fallback; they are not per-model
    # allowances.
    challenge_timeout_initial_s: int = 300
    challenge_timeout_hard_s: int = 900
    challenge_timeout_extreme_s: int = 1200
    challenge_timeout_extension_s: int = 300
    challenge_timeout_stall_s: int = 180
    challenge_timeout_extension_slots: int = 2

    # Local-only auth helper. Excluded from model serialization and never persisted.
    chatgpt_plan_auth: Any = Field(default=None, exclude=True, repr=False)
    cyber_access_program: str = "daybreakBlue"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}
