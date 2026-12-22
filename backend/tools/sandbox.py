"""Pydantic AI tool wrappers — thin delegation to backend.tools.core."""

from pydantic_ai import RunContext

from backend.deps import SolverDeps
from backend.tools.core import (
    do_bash,
    do_archive_inspect,
    do_check_findings,
    do_list_files,
    do_read_file,
    ScopedTCPClient,
    ScopedWebClient,
    do_tcp_exchange,
    do_tcp_batch_exchange,
    do_web_fetch,
    do_write_file,
)


async def bash(ctx: RunContext[SolverDeps], command: str, timeout_seconds: int = 60) -> str:
    """Execute a bash command inside the sandboxed Docker container.

    Distfiles are at /challenge/distfiles/ (read-only).
    Write generated/repaired files to /challenge/workspace/ (writable).
    This sandbox has no general network access. Use the scoped web_fetch tool for the published challenge origin.
    Run `cat /tools.txt` to see all installed tools.
    """
    return await do_bash(ctx.deps.sandbox, command, timeout_seconds)


async def read_file(ctx: RunContext[SolverDeps], path: str) -> str:
    """Read a file from the container. For distfiles use paths like /challenge/distfiles/readme.txt."""
    return await do_read_file(ctx.deps.sandbox, path)


async def write_file(ctx: RunContext[SolverDeps], path: str, content: str) -> str:
    """Write a file into the container."""
    return await do_write_file(ctx.deps.sandbox, path, content)


async def list_files(ctx: RunContext[SolverDeps], path: str = "/challenge/distfiles") -> str:
    """List files in a directory inside the container."""
    return await do_list_files(ctx.deps.sandbox, path)


async def archive_inspect(ctx: RunContext[SolverDeps], path: str) -> str:
    """Read bounded archive metadata without extracting files."""
    return await do_archive_inspect(ctx.deps.sandbox, path)


async def check_findings(ctx: RunContext[SolverDeps]) -> str:
    """Check for new findings from other agents working on the same challenge.

    Call this periodically to see if siblings have discovered useful information.
    """
    return await do_check_findings(ctx.deps.message_bus, ctx.deps.model_spec)


async def notify_coordinator(ctx: RunContext[SolverDeps], message: str) -> str:
    """Send a message to the coordinator about a strategic discovery or request.

    Use this when you find something that affects the overall competition strategy,
    like discovering a flag format pattern, a shared vulnerability across challenges,
    or when you need help from other solvers.
    """
    if ctx.deps.notify_coordinator:
        try:
            await ctx.deps.notify_coordinator(message)
            return "Message sent to coordinator."
        except Exception as e:
            return f"Notification failed: {e}"
    return "No coordinator connected."


async def web_fetch(ctx: RunContext[SolverDeps], url: str, method: str = "GET", body: str | dict[str, object] = "") -> str:
    """Fetch a URL only from the HTTP(S) origin published for this challenge.

    Requests to other origins and redirects are not followed. JSON request bodies may be passed as an object.
    """
    if ctx.deps.web_session is None:
        info = ctx.deps.challenge_meta.connection_info if ctx.deps.challenge_meta else ""
        ctx.deps.web_session = ScopedWebClient(info)
    return await ctx.deps.web_session.fetch(url, method, body)


async def tcp_exchange(
    ctx: RunContext[SolverDeps], host: str, port: int, payload: str = "", payload_base64: str = "", timeout_seconds: int = 8
) -> str:
    """Exchange a small payload with the exact `nc host port` endpoint published for this challenge."""
    connection_info = ctx.deps.challenge_meta.connection_info if ctx.deps.challenge_meta else ""
    return await do_tcp_exchange(connection_info, host, port, payload, payload_base64, timeout_seconds)


async def tcp_batch_exchange(
    ctx: RunContext[SolverDeps],
    host: str,
    port: int,
    payloads: list[str] | None = None,
    payloads_base64: list[str] | None = None,
    timeout_seconds: int = 5,
) -> str:
    """Run up to 16 independent probes against a stateless published TCP service.

    This tool is intentionally unavailable for Pwn/interactive challenges;
    use tcp_open/tcp_send/tcp_recv/tcp_close there.
    """
    connection_info = ctx.deps.challenge_meta.connection_info if ctx.deps.challenge_meta else ""
    return await do_tcp_batch_exchange(
        connection_info,
        host,
        port,
        payloads,
        payloads_base64,
        timeout_seconds,
    )


def _tcp_session(ctx: RunContext[SolverDeps]) -> ScopedTCPClient:
    if ctx.deps.tcp_session is None:
        info = ctx.deps.challenge_meta.connection_info if ctx.deps.challenge_meta else ""
        ctx.deps.tcp_session = ScopedTCPClient(info)
    return ctx.deps.tcp_session


async def tcp_open(ctx: RunContext[SolverDeps], host: str, port: int, timeout_seconds: int = 8) -> str:
    """Open one persistent interactive session with the exact published challenge TCP service."""
    return await _tcp_session(ctx).open(host, port, timeout_seconds)


async def tcp_send(ctx: RunContext[SolverDeps], payload: str = "", payload_base64: str = "", timeout_seconds: int = 3) -> str:
    """Send bytes to the active challenge TCP session and collect its response."""
    return await _tcp_session(ctx).send(payload, payload_base64, timeout_seconds)


async def tcp_recv(ctx: RunContext[SolverDeps], timeout_seconds: int = 3, max_bytes: int = 8192) -> str:
    """Read from the active challenge TCP session without sending more data."""
    return await _tcp_session(ctx).receive(timeout_seconds, max_bytes)


async def tcp_close(ctx: RunContext[SolverDeps]) -> str:
    """Close the active challenge TCP session."""
    return await _tcp_session(ctx).close()
