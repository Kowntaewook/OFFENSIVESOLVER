"""Loopback-only local web application for OFFENSIVESOLVER."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import socket
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StrictInt

from backend.agents.coordinator_core import do_spawn_swarm, do_submit_flag, generate_challenge_writeup
from backend.agents.coordinator_loop import build_deps
from backend.chatgpt_plan import ChatGPTPlanAuth, ChatGPTPlanAuthError
from backend.config import Settings
from backend.ctfd import CTFdClient, normalize_ctfd_url
from backend.poller import CTFdPoller, PollEvent
from backend.sandbox import cleanup_orphan_containers, configure_semaphore
from backend.writeups import challenge_slug

logger = logging.getLogger(__name__)

CONFIG_PATH = Path.cwd() / ".fuckingoffensive" / "settings.json"
CHALLENGES_PATH = Path.cwd() / "challenges"
WRITEUPS_PATH = Path.cwd() / "writeups"


class RingLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.records: deque[dict[str, Any]] = deque(maxlen=250)

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append({"ts": time.time(), "level": record.levelname, "message": self.format(record)})


class ConfigInput(BaseModel):
    ctfd_url: str | None = None
    ctfd_auth_mode: str | None = None
    ctfd_token: str | None = None
    ctfd_user: str | None = None
    ctfd_pass: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    ollama_base_url: str | None = None
    ollama_api_key: str | None = None
    models: list[str] | None = None
    poll_interval_s: float | None = Field(default=None, ge=1, le=10)
    max_concurrent_challenges: StrictInt | None = Field(default=None, ge=1, le=48)
    challenge_timeout_initial_s: StrictInt | None = Field(default=None, ge=60, le=3600)
    challenge_timeout_hard_s: StrictInt | None = Field(default=None, ge=60, le=7200)
    challenge_timeout_extreme_s: StrictInt | None = Field(default=None, ge=60, le=10800)
    challenge_timeout_extension_s: StrictInt | None = Field(default=None, ge=30, le=1800)
    challenge_timeout_stall_s: StrictInt | None = Field(default=None, ge=30, le=1800)
    challenge_timeout_extension_slots: StrictInt | None = Field(default=None, ge=1, le=48)
    sandbox_image: str | None = None
    auto_submit: bool | None = None
    coordinator_model: str | None = None
    cyber_access_program: str | None = None


class QueueInput(BaseModel):
    challenge_name: str


class SubmitInput(BaseModel):
    flag: str


class BumpInput(BaseModel):
    model_spec: str
    insights: str = Field(min_length=1, max_length=4000)


def _validated_sandbox_image(value: Any) -> str:
    image = str(value).strip()
    if not image or len(image) > 128 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", image):
        raise HTTPException(400, "Sandbox image must be a local Docker image name without whitespace or shell characters.")
    return image


class Runtime:
    def __init__(self) -> None:
        self.config_path = CONFIG_PATH
        self.config: dict[str, Any] = self._load_config()
        self.deps = None
        self.ctfd: CTFdClient | None = None
        self.cost_tracker = None
        self.poller: CTFdPoller | None = None
        self.runner_task: asyncio.Task | None = None
        self.coordinator_task: asyncio.Task | None = None
        self.stop_event = asyncio.Event()
        self.pending: list[str] = []
        self.queued: set[str] = set()
        self.challenge_index: dict[str, dict[str, Any]] = {}
        self.solved_names: set[str] = set()
        self.events = RingLogHandler()
        self.chatgpt_auth = ChatGPTPlanAuth(self._ensure_chatgpt_host_id)
        self.chatgpt_connect_task: asyncio.Task | None = None
        self.chatgpt_connect_error = ""

    def _ensure_chatgpt_host_id(self) -> str:
        host_id = str(self.config.get("chatgpt_ext_agent_host_id") or "")
        if not host_id.startswith("urn:uuid:"):
            host_id = f"urn:uuid:{uuid.uuid4()}"
            self.config["chatgpt_ext_agent_host_id"] = host_id
            self._save_config()
        return host_id

    def _load_config(self) -> dict[str, Any]:
        try:
            data = json.loads(self.config_path.read_text())
            return data if isinstance(data, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {}

    def _save_config(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(self.config, indent=2, ensure_ascii=False) + "\n")
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass

    def _max_concurrent_challenges(self) -> int:
        value = self.config.get("max_concurrent_challenges")
        return 8 if value is None else int(value)

    def settings(self) -> Settings:
        return Settings(
            _env_file=None,
            ctfd_url=self.config.get("ctfd_url") or "http://127.0.0.1:8000",
            ctfd_token=self.config.get("ctfd_token", ""),
            ctfd_user=self.config.get("ctfd_user", ""),
            ctfd_pass=self.config.get("ctfd_pass", ""),
            openai_api_key=self.config.get("openai_api_key", ""),
            openai_base_url=self.config.get("openai_base_url") or "https://api.openai.com/v1",
            ollama_base_url=self.config.get("ollama_base_url") or "http://127.0.0.1:11434/v1",
            ollama_api_key=self.config.get("ollama_api_key") or "ollama",
            max_concurrent_challenges=self._max_concurrent_challenges(),
            challenge_timeout_initial_s=int(self.config.get("challenge_timeout_initial_s", 300)),
            challenge_timeout_hard_s=int(self.config.get("challenge_timeout_hard_s", 900)),
            challenge_timeout_extreme_s=int(self.config.get("challenge_timeout_extreme_s", 1200)),
            challenge_timeout_extension_s=int(self.config.get("challenge_timeout_extension_s", 300)),
            challenge_timeout_stall_s=int(self.config.get("challenge_timeout_stall_s", 180)),
            challenge_timeout_extension_slots=int(self.config.get("challenge_timeout_extension_slots", 2)),
            solver_bump_initial_cooldown_s=float(self.config.get("solver_bump_initial_cooldown_s", 8.0)),
            solver_bump_max_cooldown_s=float(self.config.get("solver_bump_max_cooldown_s", 45.0)),
            solver_max_consecutive_errors=max(1, int(self.config.get("solver_max_consecutive_errors", 2))),
            container_memory_limit=self.config.get("container_memory_limit", "4g"),
            poll_interval_s=float(self.config.get("poll_interval_s", 1.5)),
            sandbox_image=self.config.get("sandbox_image", "auto"),
            trace_dir=self.config.get("trace_dir", "logs"),
            chatgpt_plan_auth=self.chatgpt_auth,
            cyber_access_program=self.config.get("cyber_access_program", "daybreakBlue"),
        )

    def public_config(self) -> dict[str, Any]:
        auth_mode = self.config.get("ctfd_auth_mode") or ("token" if self.config.get("ctfd_token") else "login")
        chatgpt_status = self.chatgpt_auth.status()
        return {
            "ctfd_url": self.config.get("ctfd_url", ""),
            "ctfd_auth_mode": auth_mode,
            "models": self.config.get("models", ["codex/gpt-daybreak-blue-latest", "codex/gpt-6-luna"]),
            "poll_interval_s": self.config.get("poll_interval_s", 1.5),
            "max_concurrent_challenges": self._max_concurrent_challenges(),
            "challenge_timeout_initial_s": self.config.get("challenge_timeout_initial_s", 300),
            "challenge_timeout_hard_s": self.config.get("challenge_timeout_hard_s", 900),
            "challenge_timeout_extreme_s": self.config.get("challenge_timeout_extreme_s", 1200),
            "challenge_timeout_extension_s": self.config.get("challenge_timeout_extension_s", 300),
            "challenge_timeout_stall_s": self.config.get("challenge_timeout_stall_s", 180),
            "challenge_timeout_extension_slots": self.config.get("challenge_timeout_extension_slots", 2),
            "sandbox_image": self.config.get("sandbox_image", "auto"),
            "auto_submit": bool(self.config.get("auto_submit", True)),
            "has_ctfd_token": bool(self.config.get("ctfd_token")),
            "has_ctfd_login": bool(self.config.get("ctfd_user") and self.config.get("ctfd_pass")),
            "has_openai_key": bool(self.config.get("openai_api_key")),
            "openai_base_url": self.config.get("openai_base_url", "https://api.openai.com/v1"),
            "ollama_base_url": self.config.get("ollama_base_url", "http://127.0.0.1:11434/v1"),
            "has_ollama_key": bool(self.config.get("ollama_api_key")),
            "coordinator_model": self.config.get("coordinator_model", ""),
            "cyber_access_program": self.config.get("cyber_access_program", "daybreakBlue"),
            "chatgpt_connected": bool(chatgpt_status["connected"]),
            "chatgpt_email": chatgpt_status["email"],
            "chatgpt_plan_usage_enabled": bool(chatgpt_status["usage_enabled"]),
        }

    def add_event(self, message: str, level: str = "INFO") -> None:
        self.events.records.append({"ts": time.time(), "level": level, "message": message})

    async def stop(self) -> None:
        if not self.runner_task:
            return
        self.stop_event.set()
        if self.coordinator_task:
            self.coordinator_task.cancel()
            await asyncio.gather(self.coordinator_task, return_exceptions=True)
            self.coordinator_task = None
        self.runner_task.cancel()
        await asyncio.gather(self.runner_task, return_exceptions=True)
        self.runner_task = None
        self.stop_event = asyncio.Event()
        if self.poller:
            await self.poller.stop()
        if self.deps:
            for swarm in self.deps.swarms.values():
                swarm.kill()
            for task in self.deps.swarm_tasks.values():
                task.cancel()
            await asyncio.gather(*self.deps.swarm_tasks.values(), return_exceptions=True)
            for swarm in self.deps.swarms.values():
                await swarm.stop()
        if self.ctfd:
            await self.ctfd.close()
        self.pending.clear()
        self.queued.clear()
        self.add_event("CTFd 감시 중지")

    async def start(self) -> None:
        if self.runner_task and not self.runner_task.done():
            return
        model_specs = self.config.get("models") or []
        if not model_specs:
            raise HTTPException(400, "Select at least one solver model before starting the watcher.")
        self._validate_models(model_specs)

        if any(spec.startswith("codex/") for spec in model_specs):
            try:
                await self.chatgpt_auth.access_token()
            except ChatGPTPlanAuthError as exc:
                raise HTTPException(400, str(exc)) from exc

        settings = self.settings()
        # The CLI configures this shared guard, but the GUI has its own start
        # path. Apply the same limit here and clear only labeled solver
        # containers left by a prior local run before opening new workers.
        configure_semaphore(max(1, settings.max_concurrent_challenges * max(1, len(model_specs))))
        try:
            await cleanup_orphan_containers(protect_running=True)
        except RuntimeError as exc:
            raise HTTPException(
                409,
                "A live OFFENSIVESOLVER container is already running; stop it before starting a new run.",
            ) from exc
        ctfd, cost_tracker, deps = build_deps(
            settings,
            model_specs=model_specs,
            challenges_root=str(CHALLENGES_PATH),
            no_submit=not bool(self.config.get("auto_submit", True)),
        )
        try:
            stubs, solved = await asyncio.gather(
                ctfd.fetch_challenge_stubs(),
                ctfd.fetch_solved_names(),
            )
        except Exception as exc:
            await ctfd.close()
            raise HTTPException(400, f"Could not connect to the configured CTFd: {exc}") from exc

        self.ctfd = ctfd
        self.cost_tracker = cost_tracker
        self.deps = deps
        self.challenge_index = {
            str(stub.get("name", "")): {
                "name": stub.get("name", ""),
                "category": stub.get("category") or "Uncategorized",
                "value": stub.get("value", 0),
                "solves": stub.get("solves", 0),
            }
            for stub in stubs if stub.get("name")
        }
        self.solved_names = set(solved)
        self.poller = CTFdPoller(ctfd=ctfd, interval_s=settings.poll_interval_s)
        await self.poller.start(initial_stubs=stubs, initial_solved=solved)
        self.pending = []
        self.queued = set()
        self.stop_event = asyncio.Event()
        self.runner_task = asyncio.create_task(self._run_workers(), name="fao-ctfd-watch")
        if self.config.get("coordinator_model"):
            self.coordinator_task = asyncio.create_task(self._run_coordinator(), name="fao-codex-coordinator")
        self.add_event(f"CTFd 감시 시작 · {len(self.challenge_index)}개 문제 확인")

    def _validate_models(self, specs: list[str]) -> None:
        for spec in specs:
            if "/" not in spec:
                raise HTTPException(400, f"Model must use provider/model format: {spec}")
            provider, model = spec.split("/", 1)
            if not model.strip():
                raise HTTPException(400, f"Model name is missing: {spec}")
            if provider == "codex" and not shutil.which("codex"):
                raise HTTPException(400, "Codex CLI was selected but the `codex` command is not installed.")
            if provider in {"openai", "openai-compatible"} and not self.config.get("openai_api_key"):
                raise HTTPException(400, "Add the OpenAI-compatible provider key first.")
            if provider not in {"codex", "openai", "openai-compatible", "ollama"}:
                raise HTTPException(400, f"Provider is not enabled in the local GUI: {provider}")

    async def _run_workers(self) -> None:
        assert self.ctfd and self.deps and self.poller
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        queued: set[str] = set()
        retry_tasks: set[asyncio.Task] = set()

        def enqueue(name: str) -> None:
            if name and name not in queued and name not in self.solved_names:
                queued.add(name)
                self.queued.add(name)
                self.pending.append(name)
                queue.put_nowait(name)

        # `challenge_index` is built from CTFd's response order. Preserve that
        # discovery order so a newly published first-blood challenge is not
        # delayed behind alphabetically earlier entries.
        for name in self.challenge_index:
            if name not in self.solved_names:
                enqueue(name)
        self.add_event(f"풀이 대기열 시작 · 열린 문제 {len(self.pending)}개")

        async def worker(worker_id: int) -> None:
            while not self.stop_event.is_set():
                try:
                    name = await asyncio.wait_for(queue.get(), timeout=0.3)
                except TimeoutError:
                    continue
                try:
                    self.queued.discard(name)
                    retry_later = False
                    if name in self.solved_names:
                        continue
                    self.add_event(f"작업자 {worker_id:02} 시작 · {name} 문제 풀이")
                    result = await do_spawn_swarm(self.deps, name)
                    if result.startswith("Swarm spawned"):
                        task = self.deps.swarm_tasks.get(name)
                        if task:
                            await task
                    elif result.startswith(("At capacity", "Long lane at capacity")):
                        retry_later = True
                        self.add_event(f"긴 문제 슬롯 대기 · {name}", "INFO")
                    elif "already queued or running" not in result:
                        self.add_event(f"풀이 결과 · {name}: {result}", "WARNING")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Challenge worker failed for %s", name)
                    self.add_event(f"풀이 오류 · {name}: {exc}", "ERROR")
                finally:
                    if name in self.pending:
                        self.pending.remove(name)
                    queued.discard(name)
                    queue.task_done()
                    if retry_later and not self.stop_event.is_set() and name not in self.solved_names:
                        async def retry_when_available(challenge_name: str) -> None:
                            await asyncio.sleep(1.0)
                            if not self.stop_event.is_set() and challenge_name not in self.solved_names:
                                enqueue(challenge_name)

                        retry_task = asyncio.create_task(
                            retry_when_available(name),
                            name=f"fao-retry-{name}",
                        )
                        retry_tasks.add(retry_task)
                        retry_task.add_done_callback(retry_tasks.discard)

        workers = [asyncio.create_task(worker(i + 1), name=f"fao-worker-{i + 1}")
                   for i in range(self.deps.max_concurrent_challenges)]
        try:
            while not self.stop_event.is_set():
                event = await self.poller.get_event(timeout=0.3)
                if event:
                    await self._handle_poll_event(event, enqueue)
                for extra in self.poller.drain_events():
                    await self._handle_poll_event(extra, enqueue)
        except asyncio.CancelledError:
            raise
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            for task in retry_tasks:
                task.cancel()
            await asyncio.gather(*retry_tasks, return_exceptions=True)
            retry_tasks.clear()

    async def _run_coordinator(self) -> None:
        if not self.deps:
            return
        from backend.agents.codex_coordinator import CodexCoordinator

        coordinator = CodexCoordinator(self.deps, model=self.config.get("coordinator_model") or "gpt-6.1-terra")
        try:
            await coordinator.start()
            await coordinator.turn(
                "CTF is live. Watch solver messages, read traces when useful, and give specific evidence-based guidance to stalled agents. "
                "The automatic queue manager launches challenge swarms; never delay a new challenge while advising."
            )
            while not self.stop_event.is_set():
                message = await asyncio.wait_for(self.deps.coordinator_inbox.get(), timeout=1.0)
                await coordinator.turn(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Codex coordinator stopped: %s", exc, exc_info=True)
            self.add_event(f"AI 코디네이터 중지 · {exc}", "WARNING")
        finally:
            await coordinator.stop()

    async def _handle_poll_event(self, event: PollEvent, enqueue) -> None:
        if event.kind == "new_challenge":
            stub = event.details.get("challenge", {})
            if stub:
                self.challenge_index[event.challenge_name] = {
                    "name": event.challenge_name,
                    "category": stub.get("category") or "Uncategorized",
                    "value": stub.get("value", 0),
                    "solves": stub.get("solves", 0),
                }
            else:
                self.challenge_index.setdefault(event.challenge_name, {
                    "name": event.challenge_name, "category": "Uncategorized", "value": 0, "solves": 0
                })
            self.add_event(f"새 문제 등록 · {event.challenge_name}")
            if self.deps:
                category = self.challenge_index[event.challenge_name]["category"]
                self.deps.coordinator_inbox.put_nowait(f"NEW CHALLENGE: {event.challenge_name} · category {category}. The automatic queue manager starts its swarm.")
            enqueue(event.challenge_name)
        elif event.kind == "challenge_solved":
            self.solved_names.add(event.challenge_name)
            self.add_event(f"CTF에서 이미 해결됨 · {event.challenge_name}")
            swarm = self.deps.swarms.get(event.challenge_name) if self.deps else None
            if self.deps:
                if swarm and swarm.confirmed_flag:
                    message = f"CTFd confirmed this swarm's flag for {event.challenge_name}. Preserve the winning solver until its detailed writeup result is recorded."
                else:
                    message = f"SOLVED ON CTF: {event.challenge_name}. Stop its active workers."
                self.deps.coordinator_inbox.put_nowait(message)
            if swarm:
                if swarm.confirmed_flag:
                    self.add_event(f"승인된 풀이 기록 마무리 대기 · {event.challenge_name}")
                else:
                    swarm.kill()

    def state(self) -> dict[str, Any]:
        active = self.runner_task is not None and not self.runner_task.done()
        challenges: list[dict[str, Any]] = []
        if self.deps:
            names = set(self.challenge_index) | set(self.deps.swarms) | set(self.pending)
            for name in names:
                meta = self.deps.challenge_metas.get(name)
                swarm = self.deps.swarms.get(name)
                task = self.deps.swarm_tasks.get(name)
                result = self.deps.results.get(name, {})
                if not result:
                    slug = challenge_slug(name)
                    if (WRITEUPS_PATH / f"{slug}.md").is_file():
                        result = {"writeup_path": f"writeups/{slug}.md", "writeup_status": "generated"}
                confirmed = name in self.solved_names or result.get("submit") == "confirmed by solver"
                status = (
                    "solved" if confirmed
                    else "queued" if name in self.pending
                    else "solving" if task and not task.done()
                    else "timeout" if result.get("status") == "timeout"
                    else "error" if result.get("status") == "error"
                    else "no_flag" if result.get("status") == "no_flag"
                    else "blocked" if result.get("status") == "cyber_safety_refused"
                    else "fallback_failed" if result.get("status") == "fallback_failed"
                    else "open"
                )
                data = self.challenge_index.get(name, {})
                challenges.append({
                    "name": name,
                    "category": (meta.category if meta else data.get("category")) or "Uncategorized",
                    "value": meta.value if meta else data.get("value", 0),
                    "solves": data.get("solves", 0),
                    "status": status,
                    "agents": swarm.get_status().get("agents", {}) if swarm else {},
                    "result": result or None,
                })
        challenges.sort(key=lambda item: (item["status"] != "solving", item["status"] != "queued", item["name"].lower()))
        total_cost = self.cost_tracker.total_cost_usd if self.cost_tracker else 0.0
        total_tokens = self.cost_tracker.total_tokens if self.cost_tracker else 0
        live_agents = sum(
            1 for challenge in challenges for agent in challenge["agents"].values() if agent.get("status") == "running"
        )
        confirmed_names = set(self.solved_names)
        if self.deps:
            confirmed_names.update(name for name, result in self.deps.results.items() if result.get("submit") == "confirmed by solver")
        return {
            "watcher": "watching" if active else "stopped",
            "source": "connected" if self.ctfd else "not_configured",
            "models_ready": len(self.config.get("models") or []),
            "challenge_count": len(challenges),
            "solved_count": len(confirmed_names),
            "queued_count": sum(item["status"] == "queued" for item in challenges),
            "active_challenges": sum(item["status"] == "solving" for item in challenges),
            "live_agents": live_agents,
            "total_cost_usd": round(total_cost, 4),
            "total_tokens": total_tokens,
            "config": self.public_config(),
            "challenges": challenges,
            "events": list(self.events.records)[-80:],
        }


runtime = Runtime()
app = FastAPI(title="OFFENSIVESOLVER", version="0.1.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.state.runtime = runtime
logging.getLogger().addHandler(runtime.events)


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return runtime.state()


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    return runtime.public_config()


@app.post("/api/config")
async def set_config(payload: ConfigInput) -> dict[str, Any]:
    if runtime.runner_task and not runtime.runner_task.done():
        raise HTTPException(409, "Stop the watcher before changing solver or CTF settings.")
    incoming = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "cyber_access_program" in incoming and incoming["cyber_access_program"] not in {"standard", "daybreakBlue"}:
        raise HTTPException(400, "Choose Standard or Daybreak Blue for ChatGPT Codex requests.")
    if "sandbox_image" in incoming:
        incoming["sandbox_image"] = _validated_sandbox_image(incoming["sandbox_image"])
    if incoming.get("ctfd_url"):
        incoming["ctfd_url"] = normalize_ctfd_url(incoming["ctfd_url"])
        parsed = urlparse(incoming["ctfd_url"])
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise HTTPException(400, "CTFd URL must be an HTTP(S) URL without embedded credentials.")
    auth_mode = incoming.get("ctfd_auth_mode", runtime.public_config()["ctfd_auth_mode"])
    if auth_mode not in {"token", "login"}:
        raise HTTPException(400, "CTFd authentication must be API token or username and password.")
    incoming["ctfd_auth_mode"] = auth_mode
    if auth_mode == "token":
        incoming["ctfd_user"] = ""
        incoming["ctfd_pass"] = ""
    else:
        incoming["ctfd_token"] = ""
    if "models" in incoming:
        incoming["models"] = list(dict.fromkeys(spec.strip() for spec in incoming["models"] if spec.strip()))
    for key in ("openai_base_url", "ollama_base_url"):
        if incoming.get(key):
            parsed = urlparse(incoming[key].strip())
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                raise HTTPException(400, f"{key} must be an HTTP(S) base URL without embedded credentials.")
            incoming[key] = incoming[key].rstrip("/")
    runtime.config.update(incoming)
    runtime._save_config()
    runtime.add_event("로컬 설정 저장됨")
    return runtime.public_config()


async def _check_ctfd_connection(candidate: dict[str, Any]) -> tuple[str, int]:
    url = normalize_ctfd_url(str(candidate.get("ctfd_url", "")))
    if not url:
        raise HTTPException(400, "Paste a CTFd competition or challenges URL first.")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, "CTFd URL must be an HTTP(S) URL without embedded credentials.")
    if candidate.get("ctfd_auth_mode", runtime.public_config()["ctfd_auth_mode"]) == "token":
        token, username, password = candidate.get("ctfd_token", ""), "", ""
    else:
        token = ""
        username, password = candidate.get("ctfd_user", ""), candidate.get("ctfd_pass", "")
    if not token and not (username and password):
        raise HTTPException(400, "Add a CTFd API token or CTFd username and password.")
    client = CTFdClient(base_url=url, token=token, username=username, password=password)
    try:
        stubs = await client.fetch_challenge_stubs()
        return url, len(stubs)
    except Exception as exc:
        raise HTTPException(400, f"CTFd connection failed: {exc}") from exc
    finally:
        await client.close()


@app.get("/api/models")
async def get_model_catalog() -> dict[str, Any]:
    models: list[dict[str, Any]] = []
    providers: dict[str, str] = {}
    try:
        models.extend(await runtime.chatgpt_auth.model_catalog())
        providers["codex"] = "connected"
    except ChatGPTPlanAuthError as exc:
        providers["codex"] = str(exc)

    for provider, base_url, key in (
        ("openai", runtime.config.get("openai_base_url", "https://api.openai.com/v1"), runtime.config.get("openai_api_key", "")),
        ("ollama", runtime.config.get("ollama_base_url", "http://127.0.0.1:11434/v1"), runtime.config.get("ollama_api_key", "ollama")),
    ):
        if provider == "openai" and not key:
            providers[provider] = "Configure an API key to load its model list."
            continue
        try:
            async with httpx.AsyncClient(timeout=3 if provider == "ollama" else 8) as client:
                response = await client.get(
                    base_url.rstrip("/") + "/models",
                    headers={"Authorization": f"Bearer {key}"} if key else {},
                )
                response.raise_for_status()
                data = response.json().get("data", [])
            for entry in data:
                model_id = str(entry.get("id", "")).strip()
                if model_id:
                    models.append({
                        "spec": f"{provider}/{model_id}",
                        "provider": provider,
                        "model": model_id,
                        "name": entry.get("name") or model_id,
                        "description": "",
                        "default": False,
                        "vision": False,
                    })
            providers[provider] = "connected"
        except Exception:
            providers[provider] = "No model list available from this endpoint."
    return {"models": models, "providers": providers}


@app.post("/api/ctfd/test")
async def test_ctfd(payload: ConfigInput) -> dict[str, Any]:
    candidate = runtime.config | payload.model_dump(exclude_unset=True, exclude_none=True)
    url, challenge_count = await _check_ctfd_connection(candidate)
    return {"ok": True, "message": f"CTFd found · {challenge_count} visible challenges", "normalized_url": url}


@app.post("/api/ctfd/connect")
async def connect_ctfd(payload: ConfigInput) -> dict[str, Any]:
    if runtime.runner_task and not runtime.runner_task.done():
        raise HTTPException(409, "Stop the watcher before changing its CTFd connection.")
    incoming = payload.model_dump(exclude_unset=True, exclude_none=True)
    candidate = runtime.config | incoming
    if "sandbox_image" in candidate:
        candidate["sandbox_image"] = _validated_sandbox_image(candidate["sandbox_image"])
    auth_mode = candidate.get("ctfd_auth_mode", runtime.public_config()["ctfd_auth_mode"])
    candidate["ctfd_auth_mode"] = auth_mode
    if auth_mode == "token":
        candidate["ctfd_user"] = ""
        candidate["ctfd_pass"] = ""
    elif auth_mode == "login":
        candidate["ctfd_token"] = ""
    else:
        raise HTTPException(400, "Choose an API token or CTFd account login.")
    url, challenge_count = await _check_ctfd_connection(candidate)
    candidate["ctfd_url"] = url
    runtime.config.update(candidate)
    runtime._save_config()
    runtime.add_event(f"CTFd 연결 완료 · 확인된 문제 {challenge_count}개")
    return {
        "ok": True,
        "message": f"Connected · {challenge_count} visible challenges",
        "config": runtime.public_config(),
    }


@app.post("/api/provider/test")
async def test_provider(payload: dict[str, str]) -> dict[str, Any]:
    provider = payload.get("provider", "")
    if provider == "codex":
        try:
            models = await runtime.chatgpt_auth.model_catalog()
            account = runtime.chatgpt_auth.status()
            return {"ok": True, "message": f"ChatGPT 플랜 연결됨 · {account['email'] or '계정 확인됨'} · 사용 가능한 모델 {len(models)}개"}
        except ChatGPTPlanAuthError as exc:
            raise HTTPException(400, str(exc)) from exc
    if provider not in {"openai", "ollama"}:
        raise HTTPException(400, "Choose Codex, OpenAI API, or Ollama.")
    base_url = runtime.config.get("openai_base_url", "https://api.openai.com/v1") if provider == "openai" else runtime.config.get("ollama_base_url", "http://127.0.0.1:11434/v1")
    key = runtime.config.get("openai_api_key", "") if provider == "openai" else runtime.config.get("ollama_api_key", "ollama")
    if provider == "openai" and not key:
        raise HTTPException(400, "Save an OpenAI API key first.")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"} if key else {})
            resp.raise_for_status()
        return {"ok": True, "message": f"Provider reachable · HTTP {resp.status_code}"}
    except Exception as exc:
        raise HTTPException(400, f"Provider check failed: {exc}") from exc


async def _finish_chatgpt_connect() -> None:
    try:
        await runtime.chatgpt_auth.sign_in()
        runtime.chatgpt_connect_error = ""
        status = runtime.chatgpt_auth.status()
        runtime.add_event(f"ChatGPT 플랜 연결 완료 · {status['email'] or '계정 확인됨'}")
    except ChatGPTPlanAuthError as exc:
        runtime.chatgpt_connect_error = str(exc)
        runtime.add_event(f"ChatGPT 플랜 연결 실패 · {exc}", "WARNING")
    except Exception:
        logger.exception("ChatGPT plan sign-in failed")
        runtime.chatgpt_connect_error = "ChatGPT 연결을 완료하지 못했습니다. 다시 시도해 주세요."
        runtime.add_event("ChatGPT 플랜 연결 실패", "WARNING")


@app.post("/api/provider/codex/connect")
async def connect_codex_account() -> dict[str, Any]:
    """Start Sign in with ChatGPT and request explicit plan-usage consent."""
    if runtime.chatgpt_connect_task and not runtime.chatgpt_connect_task.done():
        return {"status": "connecting", "message": "브라우저에서 ChatGPT 연결 승인을 기다리는 중입니다."}
    current = runtime.chatgpt_auth.status()
    if current["connected"] and current["usage_enabled"]:
        try:
            await runtime.chatgpt_auth.access_token()
            return {"status": "connected", "message": f"ChatGPT 플랜 연결됨 · {current['email'] or '계정 확인됨'}"}
        except ChatGPTPlanAuthError:
            pass
    runtime.chatgpt_connect_error = ""
    runtime.chatgpt_connect_task = asyncio.create_task(_finish_chatgpt_connect(), name="chatgpt-plan-sign-in")
    runtime.add_event("ChatGPT 플랜 연결 시작")
    return {"status": "connecting", "message": "브라우저에서 ChatGPT 플랜 사용 권한을 승인해 주세요."}


@app.get("/api/provider/codex/status")
async def codex_account_status() -> dict[str, Any]:
    if runtime.chatgpt_connect_task and not runtime.chatgpt_connect_task.done():
        return {"status": "connecting"}
    if runtime.chatgpt_connect_error:
        return {"status": "disconnected", "message": runtime.chatgpt_connect_error}
    current = runtime.chatgpt_auth.status()
    if current["connected"] and current["usage_enabled"]:
        return {"status": "connected", "message": f"ChatGPT 플랜 연결됨 · {current['email'] or '계정 확인됨'}"}
    return {"status": "disconnected", "message": current["message"]}


@app.post("/api/watcher/start")
async def start_watcher() -> dict[str, Any]:
    await runtime.start()
    return runtime.state()


@app.post("/api/watcher/stop")
async def stop_watcher() -> dict[str, Any]:
    await runtime.stop()
    return runtime.state()


@app.post("/api/queue")
async def queue_challenge(payload: QueueInput) -> dict[str, Any]:
    if not runtime.poller or not runtime.runner_task or runtime.runner_task.done():
        raise HTTPException(409, "Start the watcher before queueing a challenge.")
    if payload.challenge_name not in runtime.challenge_index:
        raise HTTPException(404, "That challenge is not present in the configured CTFd instance.")
    active_swarm = runtime.deps.swarms.get(payload.challenge_name)
    active_task = runtime.deps.swarm_tasks.get(payload.challenge_name)
    if payload.challenge_name in runtime.queued or (
        active_swarm
        and active_task
        and not active_task.done()
    ):
        raise HTTPException(409, "That challenge is already queued or running.")
    runtime.add_event(f"수동 대기열 추가 · {payload.challenge_name}")
    # The watcher loop is the only queue consumer; synthesize its standard intake event.
    runtime.poller._event_queue.put_nowait(PollEvent("new_challenge", payload.challenge_name, {"manual": True}))
    return runtime.state()


@app.post("/api/challenges/{challenge_name}/submit")
async def submit_flag(challenge_name: str, payload: SubmitInput) -> dict[str, Any]:
    if not runtime.ctfd or not runtime.deps:
        raise HTTPException(409, "Connect and start the CTFd watcher first.")
    if challenge_name not in runtime.challenge_index:
        raise HTTPException(404, "Challenge is outside the configured CTFd instance.")
    result = await do_submit_flag(runtime.deps, challenge_name, payload.flag)
    runtime.add_event(f"플래그 직접 제출 · {challenge_name} · {result}")
    return {"result": result, **runtime.state()}


@app.post("/api/challenges/{challenge_name}/writeup")
async def create_writeup(challenge_name: str) -> dict[str, Any]:
    """Create a Markdown writeup only when the user explicitly asks for it."""
    if not runtime.deps:
        raise HTTPException(409, "먼저 CTFd 감시를 시작해 주세요.")
    if challenge_name not in runtime.deps.results:
        raise HTTPException(404, "아직 풀이 결과가 없는 문제입니다.")
    try:
        path = await asyncio.to_thread(generate_challenge_writeup, runtime.deps, challenge_name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        logger.exception("Could not generate writeup for %s", challenge_name)
        result = runtime.deps.results.get(challenge_name)
        if result is not None:
            result["writeup_status"] = "failed"
            result["writeup_error"] = str(exc)[:300]
        raise HTTPException(500, "롸업을 생성하지 못했습니다.") from exc
    runtime.add_event(f"롸업 생성 완료 · {challenge_name}")
    return {"writeup_path": path, **runtime.state()}


@app.post("/api/challenges/{challenge_name}/bump")
async def bump_solver(challenge_name: str, payload: BumpInput) -> dict[str, Any]:
    swarm = runtime.deps.swarms.get(challenge_name) if runtime.deps else None
    if not swarm or payload.model_spec not in swarm.solvers:
        raise HTTPException(404, "That solver is not active for this challenge.")
    swarm.solvers[payload.model_spec].bump(payload.insights)
    runtime.add_event(f"코디네이터 지시 전달 · {challenge_name} / {payload.model_spec}")
    return runtime.state()


@app.post("/api/challenges/{challenge_name}/stop")
async def stop_challenge(challenge_name: str) -> dict[str, Any]:
    swarm = runtime.deps.swarms.get(challenge_name) if runtime.deps else None
    if not swarm:
        raise HTTPException(404, "No active solve for that challenge.")
    swarm.kill()
    runtime.add_event(f"문제 풀이 중지 · {challenge_name}")
    return runtime.state()


@app.get("/api/traces")
async def get_traces(challenge_name: str, model_spec: str) -> dict[str, Any]:
    swarm = runtime.deps.swarms.get(challenge_name) if runtime.deps else None
    solver = swarm.solvers.get(model_spec) if swarm else None
    tracer = getattr(solver, "tracer", None)
    if not tracer:
        raise HTTPException(404, "No trace is available for that solver yet.")
    events = []
    try:
        for line in Path(tracer.path).read_text().splitlines()[-100:]:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError as exc:
        raise HTTPException(404, "Trace file is not available.") from exc
    return {"events": events}


@app.get("/api/writeups/{slug}")
async def download_writeup(slug: str) -> FileResponse:
    if not re.fullmatch(r"[a-z0-9-]{1,80}", slug):
        raise HTTPException(400, "올바르지 않은 롸업 파일 이름입니다.")
    path = WRITEUPS_PATH / f"{slug}.md"
    if path.resolve().parent != WRITEUPS_PATH.resolve() or not path.is_file():
        raise HTTPException(404, "해당 롸업 파일이 없습니다.")
    return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=path.name)


@app.get("/api/logs")
async def get_logs() -> dict[str, Any]:
    return {"events": list(runtime.events.records)[-200:]}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s · %(message)s")
    uvicorn.run(app, host="127.0.0.1", port=8788, access_log=False, server_header=False)


if __name__ == "__main__":
    main()
