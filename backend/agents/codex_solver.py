"""Codex solver — drives `codex app-server` via JSON-RPC 2.0 over stdio.

Protocol shapes verified against codex-cli 0.116.0 schema:
- thread/start returns {thread: {id, ...}, ...}
- turn/start takes {threadId, input: UserInput[]}
- Dynamic tool calls arrive as item/tool/call server requests with DynamicToolCallParams
  {tool, arguments, callId, threadId, turnId}
- Client responds with DynamicToolCallResponse {contentItems: [{type, text}], success}
- Token usage via thread/tokenUsage/updated notification
- Turn completion via turn/completed notification with {threadId, turn: Turn}
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import logging
import os
import re
import time
from typing import Any

from backend.cost_tracker import CostTracker
from backend.ctfd import CTFdClient
from backend.evidence import evidence_digest, material_tool_result
from backend.loop_detect import LoopDetector
from backend.models import model_id_from_spec, supports_vision
from backend.output_types import solver_output_json_schema
from backend.prompts import ChallengeMeta, build_prompt, list_distfiles
from backend.sandbox import DockerSandbox
from backend.solver_base import CANCELLED, CORRECT_MARKERS, ERROR, FLAG_FOUND, GAVE_UP, QUOTA_ERROR, SolverResult
from backend.tools.core import ScopedTCPClient, ScopedWebClient
from backend.tools.core import (
    do_archive_inspect,
    do_bash,
    do_list_files,
    do_read_file,
    do_tcp_exchange,
    do_view_image,
    do_web_fetch,
    do_write_file,
    is_placeholder_flag,
)
from backend.tracing import SolverTracer
from backend.tool_policy import allowed_tool_names, is_interactive_tcp

logger = logging.getLogger(__name__)

_rpc_counter = itertools.count(1)

# Per-model reasoning effort (only for models that support it)
REASONING_EFFORT: dict[str, str] = {
    "gpt-5.3-codex": "xhigh",
}

CYBER_REFUSAL_MARKERS = (
    "possible cybersecurity risk",
    "access_programs.cyber",
)

FLAG_CANDIDATE_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_-]{1,31}\{[^{}\r\n]{1,200}\}")
TCP_TOOLS = {"tcp_exchange", "tcp_batch_exchange", "tcp_open", "tcp_send", "tcp_recv"}
TCP_PROBE_TOOLS = {"tcp_exchange", "tcp_batch_exchange", "tcp_send", "tcp_recv"}
MAX_TCP_NO_PROGRESS = 64


def _meaningful_flag_candidate(candidate: str) -> bool:
    """Ignore format examples from metadata such as ``LISA{...}``."""
    body = candidate[candidate.find("{") + 1 : candidate.rfind("}")].strip().lower()
    if not body or set(body) <= {".", "…"}:
        return False
    if body in {"flag", "placeholder", "your_flag", "your-flag", "changeme", "test"}:
        return False
    return not is_placeholder_flag(candidate)


def _is_cyber_safety_refusal(error: str) -> bool:
    lowered = error.lower()
    return any(marker in lowered for marker in CYBER_REFUSAL_MARKERS)


def _next_id() -> int:
    return next(_rpc_counter)


# DynamicToolSpec[] for thread/start
SANDBOX_TOOLS = [
    {
        "name": "bash",
        "description": "Execute a bash command in the Docker sandbox.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout_seconds": {"type": "integer", "default": 60},
            },
            "required": ["command"],
        },
    },
    {
        "name": "read_file",
        "description": "Read a file from the sandbox container.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
    {
        "name": "write_file",
        "description": "Write a file into the sandbox container.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
    },
    {
        "name": "list_files",
        "description": "List files in a directory in the sandbox.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "default": "/challenge/distfiles"}}},
    },
    {
        "name": "archive_inspect",
        "description": "Inspect bounded archive metadata without extracting any member.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
    {
        "name": "submit_flag",
        "description": "Submit a flag to CTFd. Returns CORRECT, ALREADY SOLVED, or INCORRECT.",
        "inputSchema": {"type": "object", "properties": {"flag": {"type": "string"}}, "required": ["flag"]},
    },
    {
        "name": "web_fetch",
        "description": "Fetch a URL only from the HTTP(S) origin published for this challenge.",
        "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}, "method": {"type": "string", "default": "GET"}, "body": {"type": "string", "default": ""}}, "required": ["url"]},
    },
    {
        "name": "tcp_exchange",
        "description": "Send one bounded payload to the exact nc host and port published for this challenge, then read a bounded response.",
        "inputSchema": {"type": "object", "properties": {"host": {"type": "string"}, "port": {"type": "integer"}, "payload": {"type": "string", "default": ""}, "payload_base64": {"type": "string", "default": ""}, "timeout_seconds": {"type": "integer", "default": 8}}, "required": ["host", "port"]},
    },
    {
        "name": "tcp_batch_exchange",
        "description": "Run up to 16 independent one-shot probes against an explicitly stateless published nc endpoint. Do not use for interactive or staged services.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer"},
                "payloads": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
                "payloads_base64": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
                "timeout_seconds": {"type": "integer", "default": 5},
            },
            "required": ["host", "port"],
        },
    },
    {
        "name": "tcp_open",
        "description": "Open a persistent interactive session to the exact nc endpoint published for this challenge and read its banner.",
        "inputSchema": {"type": "object", "properties": {"host": {"type": "string"}, "port": {"type": "integer"}, "timeout_seconds": {"type": "integer", "default": 8}}, "required": ["host", "port"]},
    },
    {
        "name": "tcp_send",
        "description": "Send a bounded payload to the open challenge TCP session and read the response.",
        "inputSchema": {"type": "object", "properties": {"payload": {"type": "string", "default": ""}, "payload_base64": {"type": "string", "default": ""}, "timeout_seconds": {"type": "integer", "default": 3}}},
    },
    {
        "name": "tcp_recv",
        "description": "Read more output from the open challenge TCP session.",
        "inputSchema": {"type": "object", "properties": {"timeout_seconds": {"type": "integer", "default": 3}, "max_bytes": {"type": "integer", "default": 8192}}},
    },
    {
        "name": "tcp_close",
        "description": "Close the open challenge TCP session.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "view_image",
        "description": "View an image file from the sandbox for visual/steg analysis.",
        "inputSchema": {"type": "object", "properties": {"filename": {"type": "string"}}, "required": ["filename"]},
    },
    {
        "name": "notify_coordinator",
        "description": "Send a strategic message to the coordinator (e.g. flag format discovery, shared vulnerability, request for help).",
        "inputSchema": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
    },
]


class CodexSolver:
    """Codex solver speaking the actual app-server JSON-RPC 2.0 protocol."""

    def __init__(
        self,
        model_spec: str,
        challenge_dir: str,
        meta: ChallengeMeta,
        ctfd: CTFdClient,
        cost_tracker: CostTracker,
        settings: object,
        cancel_event: asyncio.Event | None = None,
        no_submit: bool = False,
        submit_fn=None,
        message_bus=None,
        notify_coordinator=None,
        record_evidence=None,
    ) -> None:
        self.model_spec = model_spec
        self.model_id = model_id_from_spec(model_spec)
        self.challenge_dir = challenge_dir
        self.meta = meta
        self.message_bus = message_bus
        self.notify_coordinator = notify_coordinator
        self.record_evidence = record_evidence
        self.ctfd = ctfd
        self.cost_tracker = cost_tracker
        self.settings = settings
        self.cancel_event = cancel_event or asyncio.Event()
        self.no_submit = no_submit
        self.submit_fn = submit_fn
        self.web_session = ScopedWebClient(meta.connection_info)
        self.tcp_session = ScopedTCPClient(meta.connection_info)

        self.sandbox = DockerSandbox(
            image=getattr(settings, "sandbox_image", "auto"),
            challenge_dir=challenge_dir,
            memory_limit=getattr(settings, "container_memory_limit", "4g"),
            network_enabled=False,
            challenge_category=meta.category,
        )
        self.use_vision = supports_vision(model_spec)
        self.loop_detector = LoopDetector()
        self.tracer = SolverTracer(
            meta.name,
            self.model_id,
            log_dir=str(getattr(settings, "trace_dir", "logs")),
        )
        self.agent_name = f"{meta.name}/{self.model_id}"

        self._proc: asyncio.subprocess.Process | None = None
        self._thread_id: str | None = None
        self._turn_id: str | None = None
        self._step_count = 0
        self._flag: str | None = None
        self._confirmed = False
        self._findings = ""
        self._method_summary = ""
        self._cost_usd = 0.0
        self._bump_insights: str | None = None
        self.cyber_safety_refused = False
        self._structured_output: dict | None = None
        self._turn_error: str | None = None
        self._compact_requested = False
        self._compact_target_tokens = 0
        self._last_compact_total_tokens = 0
        self._pending_responses: dict[int, asyncio.Future] = {}
        self._reader_task: asyncio.Task | None = None
        self._turn_done: asyncio.Event = asyncio.Event()
        self._pending_candidate: str | None = None
        self._tcp_no_progress = 0
        self._turn_step_start = 0
        self._turn_budget_warned = False
        self._turn_interrupt_requested = False

    async def start(self) -> None:
        auth = getattr(self.settings, "chatgpt_plan_auth", None)
        if auth is None:
            raise RuntimeError("Connect ChatGPT in OFFENSIVESOLVER before starting a Codex solver.")
        access_token = await auth.access_token()

        await self.sandbox.start()

        arch_result = await self.sandbox.exec("uname -m", timeout_s=10)
        container_arch = arch_result.stdout.strip() or "unknown"
        if self.sandbox.selection:
            self.tracer.event(
                "sandbox_selection",
                requested_profile=self.sandbox.selection.requested,
                selected_image=self.sandbox.selection.image,
                selected_image_id=self.sandbox.selection.image_id,
                fallback=self.sandbox.selection.image != self.sandbox.selection.requested
                and self.sandbox.selection.requested == "auto",
                reason=self.sandbox.selection.reason,
                container_arch=container_arch,
                ghidra_available="ghidra" in self.sandbox.selection.image.lower(),
                qemu_available="qemu" in self.sandbox.selection.image.lower(),
                binary_architectures=self.sandbox.selection.binary_architectures,
                archive_scan_limited=self.sandbox.selection.archive_scan_limited,
                image_architecture=self.sandbox.selection.image_architecture,
            )

        distfile_names = list_distfiles(self.challenge_dir)
        system_prompt = build_prompt(
            self.meta, distfile_names, container_arch=container_arch,
            has_named_tools=True,
        )

        child_env = os.environ.copy()
        child_env["ACCESS_TOKEN"] = access_token
        self._proc = await asyncio.create_subprocess_exec(
            "codex", "app-server", "--listen", "stdio://",
            "-c", 'model_provider="openai_chatgpt_plan"',
            "-c", 'model_providers.openai_chatgpt_plan.name="ChatGPT plan"',
            "-c", 'model_providers.openai_chatgpt_plan.base_url="https://api.openai.com/v1"',
            "-c", 'model_providers.openai_chatgpt_plan.env_key="ACCESS_TOKEN"',
            "-c", 'model_providers.openai_chatgpt_plan.wire_api="responses"',
            "-c", 'model_providers.openai_chatgpt_plan.requires_openai_auth=false',
            "-c", 'model_providers.openai_chatgpt_plan.supports_websockets=false',
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env,
        )

        self._reader_task = asyncio.create_task(self._read_loop())

        # Initialize handshake: send initialize request, then initialized notification
        await self._rpc("initialize", {
            "clientInfo": {"name": "OFFENSIVESOLVER", "title": "OFFENSIVESOLVER", "version": "0.1.0"},
            "capabilities": {"experimentalApi": True},
        })
        await self._send_notification("initialized", {})

        # thread/start — personality is enum, system prompt in baseInstructions
        # Prepend sandbox path reminder to prevent models from using host paths
        allowed_names = allowed_tool_names(
            self.meta.category,
            self.meta.connection_info,
            connection_mode=getattr(self.meta, "connection_mode", ""),
            description=self.meta.description,
            use_vision=self.use_vision,
        )
        dynamic_tools = [tool for tool in SANDBOX_TOOLS if tool["name"] in allowed_names]
        tool_names = [t["name"] for t in dynamic_tools]
        sandbox_preamble = (
            "IMPORTANT: You are running inside a Docker sandbox. "
            "All files are under /challenge/ — distfiles at /challenge/distfiles/, "
            "workspace at /challenge/workspace/. Do NOT use any paths outside /challenge/. "
            f"Your tools: {', '.join(tool_names)}. Use these for ALL operations.\n\n"
        )
        thread_params = {
            "model": self.model_id,
            "personality": "pragmatic",
            "baseInstructions": sandbox_preamble + system_prompt,
            "cwd": "/challenge",
            "approvalPolicy": "on-request",
            "sandbox": "read-only",
            "dynamicTools": dynamic_tools,
        }
        # Reasoning effort for models that support it
        reasoning = REASONING_EFFORT.get(self.model_id)
        if reasoning:
            thread_params["reasoningEffort"] = reasoning
        resp = await self._rpc("thread/start", thread_params)
        # ThreadStartResponse: result.thread.id
        self._thread_id = resp.get("result", {}).get("thread", {}).get("id", "")

        self.tracer.event("start", challenge=self.meta.name, model=self.model_id)
        logger.info(f"[{self.agent_name}] Codex solver started (thread={self._thread_id})")

    async def _rpc(self, method: str, params: dict | None = None) -> dict:
        assert self._proc and self._proc.stdin
        msg_id = _next_id()
        msg: dict[str, Any] = {"id": msg_id, "method": method}
        if params:
            msg["params"] = params

        future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self._pending_responses[msg_id] = future

        self._proc.stdin.write((json.dumps(msg) + "\n").encode())
        await self._proc.stdin.drain()
        try:
            return await asyncio.wait_for(future, timeout=300)
        finally:
            self._pending_responses.pop(msg_id, None)

    async def _respond_to_request(self, request_id: int, result: Any) -> None:
        """Send a JSON-RPC response to a server request (e.g. item/tool/call)."""
        assert self._proc and self._proc.stdin
        resp = {"id": request_id, "result": result}
        self._proc.stdin.write((json.dumps(resp) + "\n").encode())
        await self._proc.stdin.drain()

    async def _send_notification(self, method: str, params: dict | None = None) -> None:
        """Send a JSON-RPC notification (no id, no response expected)."""
        assert self._proc and self._proc.stdin
        msg: dict[str, Any] = {"method": method}
        if params:
            msg["params"] = params
        self._proc.stdin.write((json.dumps(msg) + "\n").encode())
        await self._proc.stdin.drain()

    async def _read_loop(self) -> None:
        """Read JSON-RPC messages: responses, notifications, and server requests."""
        assert self._proc and self._proc.stdout
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                self._turn_done.set()
                break
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue

            msg_id = msg.get("id")
            if msg_id is not None and ("result" in msg or "error" in msg):
                future = self._pending_responses.pop(msg_id, None)
                if future and not future.done():
                    if "error" in msg:
                        err = msg["error"]
                        logger.error(f"[{self.agent_name}] RPC error: {err}")
                        future.set_exception(RuntimeError(f"Codex RPC error: {err}"))
                    else:
                        future.set_result(msg)
                continue

            method = msg.get("method", "")
            params = msg.get("params", {})

            # Server request: dynamic tool call
            if method == "item/tool/call" and msg_id is not None:
                self._turn_id = params.get("turnId") or self._turn_id
                await self._handle_tool_call(msg_id, params)

            # Notification: item completed — assistant text arrives here
            elif method == "item/completed":
                item = params.get("item", params)
                if item.get("type") == "agentMessage":
                    text = item.get("text", "")
                    phase = item.get("phase")  # "commentary" | "final_answer" | null
                    if text:
                        self._findings = text[:2000]
                        if phase != "commentary" and text.lstrip()[:1] == "{":
                            try:
                                parsed = json.loads(text)
                                if isinstance(parsed, dict) and "type" in parsed:
                                    self._structured_output = parsed
                            except (json.JSONDecodeError, ValueError):
                                pass

            # Notification: turn completed — signals the turn is done
            elif method == "turn/completed":
                turn = params.get("turn", {})
                status = turn.get("status", "")
                if status == "failed":
                    error = turn.get("error", {})
                    if isinstance(error, dict):
                        # Include all error fields for robust quota classification
                        parts = [error.get("message", "unknown error")]
                        codex_info = error.get("codexErrorInfo", {})
                        if isinstance(codex_info, dict):
                            parts.append(str(codex_info))
                        additional = error.get("additionalDetails")
                        if additional:
                            parts.append(str(additional))
                        error_msg = " | ".join(parts)
                    else:
                        error_msg = str(error)
                    self._turn_error = error_msg
                    logger.error(f"[{self.agent_name}] Turn failed: {error_msg}")
                    self.tracer.event("turn_failed", error=error_msg, step=self._step_count)
                    self._findings = f"Turn failed: {error_msg}"
                    self._structured_output = None
                else:
                    self._turn_error = None
                self._turn_done.set()

            # Notification: token usage updated
            # params: {threadId, turnId, tokenUsage: {last: TokenUsageBreakdown, total: TokenUsageBreakdown}}
            elif method == "thread/tokenUsage/updated":
                token_usage = params.get("tokenUsage", {})
                last = token_usage.get("last", {})
                total = token_usage.get("total", {})

                # Mark compaction from the reader, but do not call RPC here.
                # The response to thread/compact/start is read by this same
                # task, so awaiting it here would deadlock the JSON-RPC loop.
                context_window = token_usage.get("modelContextWindow")
                try:
                    total_tokens = int(total.get("totalTokens", 0) or 0)
                except (TypeError, ValueError):
                    total_tokens = 0
                threshold = max(32_000, int(getattr(self.settings, "context_compaction_threshold_tokens", 256_000)))
                interactive = is_interactive_tcp(
                    self.meta.category,
                    self.meta.connection_info,
                    getattr(self.meta, "connection_mode", ""),
                    self.meta.description,
                )
                ratio_trigger = bool(context_window and total_tokens > context_window * 0.7)
                periodic_trigger = total_tokens - self._last_compact_total_tokens >= threshold
                if not interactive and (ratio_trigger or periodic_trigger) and not self._compact_requested:
                    self._compact_requested = True
                    self._compact_target_tokens = total_tokens
                    logger.info(
                        "[%s] Compaction scheduled (%s tokens, window=%s)",
                        self.agent_name,
                        total_tokens,
                        context_window or "unknown",
                    )

                self.cost_tracker.record_tokens(
                    self.agent_name, self.model_id,
                    input_tokens=last.get("inputTokens", 0),
                    output_tokens=last.get("outputTokens", 0),
                    cache_read_tokens=last.get("cachedInputTokens", 0),
                    provider_spec="codex",
                )
                agent_usage = self.cost_tracker.by_agent.get(self.agent_name)
                self._cost_usd = agent_usage.cost_usd if agent_usage else 0.0
                self.tracer.usage(
                    total.get("inputTokens", 0),
                    total.get("outputTokens", 0),
                    total.get("cachedInputTokens", 0),
                    self._cost_usd,
                )

    async def _compact_thread(self) -> None:
        """Compact outside the reader task so JSON-RPC responses keep flowing."""
        if not self._compact_requested or not self._thread_id:
            return
        self._compact_requested = False
        target = self._compact_target_tokens
        try:
            await asyncio.wait_for(
                self._rpc("thread/compact/start", {"threadId": self._thread_id}),
                timeout=30,
            )
            self._last_compact_total_tokens = max(self._last_compact_total_tokens, target)
            self.tracer.event("compact_requested", tokens=target)
        except Exception as exc:
            logger.warning("[%s] Compaction request failed: %s", self.agent_name, exc)
            self.tracer.event("compact_failed", tokens=target, error=str(exc))

    def _schedule_turn_interrupt(self, reason: str) -> None:
        """Interrupt the active model turn after a confirmed/cancelled result.

        The reader task must keep consuming JSON-RPC responses, so this is
        deliberately scheduled rather than awaited from ``_read_loop``.
        """
        if self._turn_interrupt_requested or not self._thread_id or not self._turn_id:
            return
        self._turn_interrupt_requested = True
        self.tracer.event("turn_interrupt_requested", reason=reason)
        asyncio.create_task(self._interrupt_turn(self._thread_id, self._turn_id), name=f"interrupt-{self.agent_name}")

    async def _interrupt_turn(self, thread_id: str, turn_id: str) -> None:
        try:
            await asyncio.wait_for(
                self._rpc("turn/interrupt", {"threadId": thread_id, "turnId": turn_id}),
                timeout=10,
            )
            self.tracer.event("turn_interrupted", turn_id=turn_id)
        except Exception as exc:
            # Some app-server versions finish a turn before accepting the
            # interrupt. The solver still has the confirmed result, so this is
            # diagnostic rather than a solve failure.
            logger.debug("[%s] Turn interrupt unavailable: %s", self.agent_name, exc)
            self.tracer.event("turn_interrupt_failed", error=str(exc))

    async def _handle_tool_call(self, request_id: int, params: dict) -> None:
        """Handle item/tool/call server request. Params are DynamicToolCallParams."""
        tool_name = params.get("tool", "")
        try:
            args = params.get("arguments", {})
            if isinstance(args, str):
                args = json.loads(args)
        except Exception:
            args = {}

        # Once a solver or a sibling has confirmed the flag, no later dynamic
        # tool call should keep the turn alive or touch the challenge service.
        if self._confirmed or self.cancel_event.is_set():
            reason = (
                "ALREADY SOLVED — stop making tool calls and return the confirmed result."
                if self._confirmed
                else "CANCELLED — another solver already confirmed this challenge."
            )
            self.tracer.event("tool_blocked", tool=tool_name, reason=reason)
            await self._respond_to_request(request_id, {
                "contentItems": [{"type": "inputText", "text": reason}],
                "success": True,
            })
            self._schedule_turn_interrupt("confirmed" if self._confirmed else "cancelled")
            return

        # A flag-shaped value from a scoped service is a stronger signal than
        # another blind network probe. Permit local validation, but require the
        # model to submit/validate the observed candidate before probing TCP/Web
        # again. Incorrect candidates clear this gate in the submit path.
        if self._pending_candidate and tool_name in (TCP_TOOLS | {"web_fetch"}):
            message = (
                f"Candidate already observed: {self._pending_candidate}. "
                "Submit or locally validate this candidate before another network probe."
            )
            self.tracer.event("candidate_gate", tool=tool_name, candidate=self._pending_candidate)
            await self._respond_to_request(request_id, {
                "contentItems": [{"type": "inputText", "text": message}],
                "success": True,
            })
            return

        if self._tcp_no_progress >= MAX_TCP_NO_PROGRESS and tool_name in TCP_TOOLS:
            message = (
                f"TCP probe budget exhausted after {self._tcp_no_progress} non-progress responses. "
                "Stop scanning and reassess the supplied artifact or submit a verified candidate."
            )
            self.tracer.event("tcp_probe_budget", tool=tool_name, count=self._tcp_no_progress)
            await self._respond_to_request(request_id, {
                "contentItems": [{"type": "inputText", "text": message}],
                "success": True,
            })
            return

        max_steps = max(8, int(getattr(self.settings, "max_tool_steps_per_turn", 48)))
        if self._step_count - self._turn_step_start >= max_steps and tool_name != "submit_flag":
            message = (
                f"Turn tool budget reached after {max_steps} calls. "
                "Stop probing, summarize the verified evidence, and return a structured result; "
                "call submit_flag first if a candidate has already been observed."
            )
            if not self._turn_budget_warned:
                self._turn_budget_warned = True
                self.tracer.event("turn_tool_budget", limit=max_steps, step=self._step_count)
            await self._respond_to_request(request_id, {
                "contentItems": [{"type": "inputText", "text": message}],
                "success": True,
            })
            return

        self._step_count += 1
        self.tracer.tool_call(tool_name, args, self._step_count)

        loop_status = self.loop_detector.check(tool_name, args)
        if loop_status == "break":
            self.tracer.event("loop_break", tool=tool_name, step=self._step_count)
            result = "Loop detected — try a completely different approach."
        else:
            result = await self._exec_tool(tool_name, args)
            if loop_status == "warn" and isinstance(result, str):
                from backend.loop_detect import LOOP_WARNING_MESSAGE
                result = f"{result}\n\n{LOOP_WARNING_MESSAGE}"

        # Count novel, substantive evidence rather than raw tool-step
        # activity. The swarm deduplicates these digests and bounds the state.
        if self.record_evidence and material_tool_result(tool_name, args, result):
            if tool_name == "write_file":
                stable = evidence_digest(
                    "workspace_artifact",
                    f"{args.get('path', '')}\0{args.get('content', '')}",
                )
                self.record_evidence("workspace_artifact", stable)
            elif tool_name != "submit_flag":
                self.record_evidence(f"tool:{tool_name}", evidence_digest(tool_name, result))

        # Build content items — handle image tuples from view_image
        if isinstance(result, tuple):
            image_bytes, mime_type = result
            data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode()}"
            content_items = [{"type": "inputImage", "imageUrl": data_url}]
            self.tracer.tool_result(tool_name, f"image:{mime_type}:{len(image_bytes)}b", self._step_count)
        else:
            result_text = str(result)

            if tool_name in TCP_PROBE_TOOLS:
                lowered = result_text.lower()
                no_progress = any(
                    marker in lowered
                    for marker in (
                        "no disclosure",
                        "no useful disclosure",
                        "format rejected",
                        "no response before timeout",
                        "remote service closed the connection",
                    )
                )
                self._tcp_no_progress = self._tcp_no_progress + 1 if no_progress else 0

            candidates = [
                candidate for candidate in FLAG_CANDIDATE_RE.findall(result_text)
                if _meaningful_flag_candidate(candidate)
            ]
            if tool_name != "submit_flag" and candidates:
                self._pending_candidate = candidates[0]
                result_text = (
                    f"{result_text}\n\nFLAG-SHAPED CANDIDATE OBSERVED: {self._pending_candidate}. "
                    "Stop probing, locally validate it if needed, then call submit_flag immediately."
                )
                self.tracer.event("candidate_observed", candidate=self._pending_candidate, tool=tool_name, step=self._step_count)
                if self.notify_coordinator:
                    await self.notify_coordinator(
                        f"Candidate observed from {tool_name}; validate before another probe."
                    )
            elif tool_name == "submit_flag":
                if any(marker in result_text for marker in CORRECT_MARKERS):
                    self._pending_candidate = None
                elif "INCORRECT" in result_text.upper():
                    self._pending_candidate = None

            self.tracer.tool_result(tool_name, result_text[:500], self._step_count)

            if self._step_count % 5 == 0 and self.message_bus:
                from backend.tools.core import do_check_findings
                findings = await do_check_findings(self.message_bus, self.model_spec)
                if findings and "No new findings" not in findings:
                    result_text = f"{result_text}\n\n---\n{findings}"

            content_items = [{"type": "inputText", "text": result_text}]

        await self._respond_to_request(request_id, {
            "contentItems": content_items,
            "success": True,
        })
        if self._confirmed:
            self._schedule_turn_interrupt("confirmed")

    async def _exec_tool(self, name: str, args: dict) -> str | tuple[bytes, str]:
        if name == "bash":
            return await do_bash(self.sandbox, args.get("command", ""), args.get("timeout_seconds", 60))
        elif name == "read_file":
            return str(await do_read_file(self.sandbox, args.get("path", "")))
        elif name == "write_file":
            return await do_write_file(self.sandbox, args.get("path", ""), args.get("content", ""))
        elif name == "list_files":
            return await do_list_files(self.sandbox, args.get("path", "/challenge/distfiles"))
        elif name == "archive_inspect":
            return await do_archive_inspect(self.sandbox, args.get("path", ""))
        elif name == "submit_flag":
            flag = args.get("flag", "")
            if self.no_submit:
                return f'DRY RUN — would submit "{flag}"'
            if self.submit_fn:
                display, is_confirmed = await self.submit_fn(flag)
            else:
                from backend.tools.core import do_submit_flag
                display, is_confirmed = await do_submit_flag(self.ctfd, self.meta.name, flag)
            if is_confirmed:
                self._confirmed = True
                self._flag = flag
            return display
        elif name == "web_fetch":
            return await self.web_session.fetch(args.get("url", ""), args.get("method", "GET"), args.get("body", ""))
        elif name == "tcp_exchange":
            return await do_tcp_exchange(self.meta.connection_info, args.get("host", ""), args.get("port", 0), args.get("payload", ""), args.get("payload_base64", ""), args.get("timeout_seconds", 8))
        elif name == "tcp_batch_exchange":
            from backend.tools.core import do_tcp_batch_exchange
            return await do_tcp_batch_exchange(
                self.meta.connection_info,
                args.get("host", ""),
                args.get("port", 0),
                args.get("payloads"),
                args.get("payloads_base64"),
                args.get("timeout_seconds", 5),
            )
        elif name == "tcp_open":
            return await self.tcp_session.open(args.get("host", ""), args.get("port", 0), args.get("timeout_seconds", 8))
        elif name == "tcp_send":
            return await self.tcp_session.send(args.get("payload", ""), args.get("payload_base64", ""), args.get("timeout_seconds", 3))
        elif name == "tcp_recv":
            return await self.tcp_session.receive(args.get("timeout_seconds", 3), args.get("max_bytes", 8192))
        elif name == "tcp_close":
            return await self.tcp_session.close()
        elif name == "view_image":
            return await do_view_image(self.sandbox, args.get("filename", ""), use_vision=self.use_vision)
        elif name == "notify_coordinator":
            if self.notify_coordinator:
                await self.notify_coordinator(args.get("message", ""))
                return "Message sent to coordinator."
            return "No coordinator connected."
        return f"Unknown tool: {name}"

    async def run_until_done_or_gave_up(self) -> SolverResult:
        if not self._proc:
            await self.start()
        assert self._thread_id

        if self._bump_insights:
            prompt_text = (
                "Your previous attempt did not find the flag. "
                f"Insights from other agents:\n\n{self._bump_insights}\n\n"
                "Try a different approach."
            )
            self._bump_insights = None
        elif self._step_count == 0:
            prompt_text = "Solve this CTF challenge."
        else:
            prompt_text = "Continue solving. Try a different approach."

        try:
            while True:
                turn_started = time.monotonic()
                self._turn_step_start = self._step_count
                self._turn_budget_warned = False
                self._turn_interrupt_requested = False
                self._turn_done.clear()
                self._structured_output = None
                self._turn_error = None
                turn_start = await self._rpc("turn/start", {
                    "threadId": self._thread_id,
                    "input": [{"type": "text", "text": prompt_text}],
                    "outputSchema": solver_output_json_schema(),
                    "cyberAccessProgram": getattr(self.settings, "cyber_access_program", "daybreakBlue"),
                })
                turn_data = turn_start.get("result", {}).get("turn", {})
                self._turn_id = turn_data.get("id") or self._turn_id

                await self._turn_done.wait()
                self.tracer.event(
                    "turn_complete",
                    duration=round(time.monotonic() - turn_started, 1),
                    steps=self._step_count,
                )
                break

            if self._turn_error:
                err = self._turn_error.lower()
                if _is_cyber_safety_refusal(self._turn_error):
                    self.cyber_safety_refused = True
                    self._findings = f"Turn failed: {self._turn_error}"
                # Context overflow is terminal — don't fallback, just error
                if "context_length" in err or "context window" in err:
                    return self._result(ERROR)
                if any(k in err for k in ("quota", "rate", "capacity", "usage")):
                    return self._result(QUOTA_ERROR)
                return self._result(ERROR)

            if self._structured_output:
                if self._structured_output.get("type") == "flag_found":
                    self._flag = self._structured_output.get("flag")
                    self._method_summary = self._structured_output.get("method", "")
                    self._findings = f"Flag found via {self._method_summary or '?'}: {self._flag}"
                    if self.no_submit:
                        self._confirmed = True

            if self._confirmed and self._flag:
                return self._result(FLAG_FOUND)
            # Do not spend a compaction round after a successful submission;
            # compact only when the thread is about to be reused for a bump.
            await self._compact_thread()
            return self._result(GAVE_UP)

        except asyncio.CancelledError:
            return self._result(CANCELLED)
        except Exception as e:
            error_str = str(e)
            logger.error(f"[{self.agent_name}] Error: {e}", exc_info=True)
            self._findings = f"Error: {e}"
            self.tracer.event("error", error=error_str)
            if "quota" in error_str.lower() or "rate" in error_str.lower():
                return self._result(QUOTA_ERROR)
            return self._result(ERROR)

    def bump(self, insights: str) -> None:
        self._bump_insights = insights
        self.loop_detector.reset()
        self._pending_candidate = None
        self._tcp_no_progress = 0
        self.tracer.event("bump", insights=insights[:500])

    def _result(self, status: str) -> SolverResult:
        self.tracer.event("finish", status=status, flag=self._flag, confirmed=self._confirmed)
        return SolverResult(
            flag=self._flag, status=status,
            findings_summary=self._findings[:2000],
            step_count=self._step_count,
            cost_usd=self._cost_usd, log_path=self.tracer.path,
            method_summary=self._method_summary,
        )

    async def stop(self) -> None:
        self.tracer.event("stop", step_count=self._step_count)
        await self.web_session.close()
        await self.tcp_session.close()
        self.tracer.close()
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
        if self._proc:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self.sandbox:
            await self.sandbox.stop()
