"""SDK-agnostic tool logic — pure async functions, no Pydantic AI types."""

import re
import asyncio
import base64
import json
import shlex
from pathlib import Path
from urllib.parse import urlparse

import httpx

MAX_OUTPUT = 24_000


def _truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    lines = text.split("\n")
    head = "\n".join(lines[:200])
    return head[:limit] + f"\n... [truncated — {len(text)} total chars, {len(lines)} lines]"


async def do_bash(sandbox, command: str, timeout_seconds: int = 60) -> str:
    result = await sandbox.exec(command, timeout_s=timeout_seconds)
    parts: list[str] = []
    if result.stdout:
        parts.append(result.stdout)
    if result.stderr:
        parts.append(f"[stderr]\n{result.stderr}")
    if result.exit_code != 0:
        parts.append(f"[exit {result.exit_code}]")
    out = "\n".join(parts).strip() or "(no output)"
    return _truncate(out)


async def do_read_file(sandbox, path: str) -> str:
    try:
        data = await sandbox.read_file(path)
    except Exception as e:
        return f"Error reading file: {e}"

    if isinstance(data, bytes):
        sample = data[:4096]
        non_text = sum(
            1
            for b in sample
            if b == 0 or (b < 9 and b not in (7, 8)) or (9 < b < 13) or (13 < b < 32 and b != 27)
        )
        if len(sample) > 0 and non_text / len(sample) > 0.05:
            return (
                f"Binary file ({len(data)} bytes) — use bash to inspect it:\n"
                f"  file {path}\n"
                f"  xxd {path} | head -40\n"
                f"  strings {path}\n"
                f"  exiftool {path}\n"
                f"  binwalk {path}"
            )
        return _truncate(data.decode("utf-8", errors="replace"))

    return _truncate(data) if isinstance(data, str) else data


async def do_write_file(sandbox, path: str, content: str) -> str:
    try:
        await sandbox.write_file(path, content)
        return f"Written {len(content)} bytes to {path}"
    except Exception as e:
        return f"Error writing file: {e}"


async def do_list_files(sandbox, path: str = "/challenge/distfiles") -> str:
    result = await sandbox.exec(f"ls -la {shlex.quote(path)}")
    out = result.stdout.strip()
    if result.exit_code != 0:
        return result.stderr.strip() or f"Error listing {path}"
    return out or f"{path} is empty."


async def do_archive_inspect(sandbox, path: str) -> str:
    """Inspect archive metadata without extracting any member.

    The host-side preflight may encounter ZIP formats that Python's
    ``zipfile`` cannot parse, and CTF archives can deliberately declare
    enormous uncompressed sizes.  Keep the solver on the bounded `file` /
    `zipinfo` path instead of making an archive parser failure fatal.
    """
    candidate = Path(path)
    allowed_roots = (Path("/challenge/distfiles"), Path("/challenge/workspace"))
    if candidate.is_absolute() is False or ".." in candidate.parts or not any(
        candidate == root or root in candidate.parents for root in allowed_roots
    ):
        return "Archive inspection blocked: path must stay under /challenge/distfiles or /challenge/workspace."

    quoted = shlex.quote(str(candidate))
    command = (
        f"file --brief --dereference -- {quoted} 2>&1; "
        f"case {quoted} in "
        f"*.zip|*.ZIP) (zipinfo -l -- {quoted} 2>&1 || true) | head -n 128 ;; "
        f"*.tar|*.tar.gz|*.tgz|*.tar.xz|*.tar.bz2) (tar -tvf {quoted} 2>&1 || true) | head -n 128 ;; "
        f"*) echo 'No bounded archive listing available for this suffix.' ;; esac"
    )
    result = await sandbox.exec(command, timeout_s=15)
    output = result.stdout or result.stderr or "(no archive metadata returned)"
    return _truncate(
        "Archive metadata only; no member was extracted.\n" + output,
        limit=12_000,
    )


async def do_submit_flag(ctfd, challenge_name: str, flag: str) -> tuple[str, bool]:
    """Submit a flag. Returns (display_message, is_confirmed)."""
    flag = flag.strip()
    if not flag:
        return "Empty flag — nothing to submit.", False
    if is_placeholder_flag(flag):
        return "Placeholder flag blocked — submit a candidate recovered from challenge evidence.", False

    try:
        result = await ctfd.submit_flag(challenge_name, flag)
        is_confirmed = result.status in ("correct", "already_solved")
        return result.display, is_confirmed
    except Exception as e:
        return f"submit_flag error: {e}", False


def is_placeholder_flag(flag: str) -> bool:
    return bool(re.fullmatch(
        r"(?i)(?:CTF|FLAG|PICOCTF|YOUR[_ -]?FLAG)\{(?:FLAG|PLACEHOLDER|TEST|EXAMPLE|CHANGEME|TODO|YOUR[_ -]?FLAG)(?:[_ -]?(?:VALUE|HERE))?\}",
        flag.strip(),
    ))


def _challenge_origin(connection_info: str) -> tuple[str, str, int] | None:
    """Find one explicitly published HTTP origin in challenge connection info."""
    match = re.search(r"https?://[^\s<>\"'`]+", connection_info or "", re.IGNORECASE)
    if not match:
        return None
    parsed = urlparse(match.group(0).rstrip(".,);]"))
    if not parsed.hostname or parsed.username or parsed.password:
        return None
    scheme = parsed.scheme.lower()
    return scheme, parsed.hostname.lower(), parsed.port or (443 if scheme == "https" else 80)


def _challenge_tcp_endpoint(connection_info: str) -> tuple[str, int] | None:
    match = re.search(r"\b(?:nc|ncat|netcat)\s+(?:-[A-Za-z]+\s+)*([\w.-]+|\[[0-9a-fA-F:]+\])\s+(\d{1,5})\b", connection_info or "")
    if not match:
        return None
    host = match.group(1).strip("[]").lower()
    port = int(match.group(2))
    return (host, port) if 1 <= port <= 65535 else None


class ScopedTCPClient:
    """One persistent, per-solver stream restricted to a challenge's published nc endpoint."""

    def __init__(self, connection_info: str) -> None:
        self.connection_info = connection_info
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.endpoint: tuple[str, int] | None = None
        self.lock = asyncio.Lock()

    async def open(self, host: str, port: int, timeout_seconds: int = 8) -> str:
        allowed = _challenge_tcp_endpoint(self.connection_info)
        target = (host.strip("[]").lower(), int(port))
        if not allowed or target != allowed:
            return "Connection blocked: host and port must exactly match the challenge's published nc endpoint."
        if not 1 <= int(timeout_seconds) <= 15:
            return "Connection blocked: timeout must be between 1 and 15 seconds."
        async with self.lock:
            await self.close()
            try:
                self.reader, self.writer = await asyncio.wait_for(asyncio.open_connection(*allowed), timeout=timeout_seconds)
                self.endpoint = allowed
                banner = await self._read(4096, 0.6)
                return f"Connected to published challenge endpoint {allowed[0]}:{allowed[1]}.\n{banner or '(no banner yet)'}"
            except Exception as exc:
                self.reader = None
                self.writer = None
                self.endpoint = None
                return f"TCP connection failed: {exc}"

    async def send(self, payload: str = "", payload_base64: str = "", timeout_seconds: int = 3) -> str:
        try:
            data = base64.b64decode(payload_base64, validate=True) if payload_base64 else payload.encode()
        except Exception:
            return "Send failed: payload_base64 is invalid."
        if len(data) > 65536:
            return "Send blocked: payload is limited to 64 KiB."
        if not 1 <= int(timeout_seconds) <= 15:
            return "Send blocked: timeout must be between 1 and 15 seconds."
        async with self.lock:
            if not self.writer or not self.reader or self.writer.is_closing():
                return "No active TCP session. Call tcp_open first."
            try:
                self.writer.write(data)
                await self.writer.drain()
                return await self._read(8192, timeout_seconds) or "(no response before timeout)"
            except Exception as exc:
                await self.close()
                return f"TCP send failed: {exc}"

    async def receive(self, timeout_seconds: int = 3, max_bytes: int = 8192) -> str:
        if not 1 <= int(timeout_seconds) <= 15 or not 1 <= int(max_bytes) <= 16384:
            return "Receive blocked: timeout must be 1–15 seconds and max_bytes 1–16384."
        async with self.lock:
            if not self.reader or not self.writer or self.writer.is_closing():
                return "No active TCP session. Call tcp_open first."
            return await self._read(max_bytes, timeout_seconds) or "(no response before timeout)"

    async def _read(self, max_bytes: int, timeout_seconds: float) -> str:
        if not self.reader:
            return ""
        try:
            data = await asyncio.wait_for(self.reader.read(max_bytes), timeout=timeout_seconds)
        except TimeoutError:
            return ""
        if not data:
            return "(remote service closed the connection)"
        return data.decode("utf-8", errors="replace")

    async def close(self) -> str:
        writer, self.writer = self.writer, None
        self.reader = None
        self.endpoint = None
        if writer:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
        return "TCP session closed."


async def do_tcp_exchange(connection_info: str, host: str, port: int, payload: str = "", payload_base64: str = "", timeout_seconds: int = 8) -> str:
    """Exchange one bounded payload with the exact TCP endpoint published for this challenge."""
    target = _challenge_tcp_endpoint(connection_info)
    if not target or (host.strip("[]").lower(), int(port)) != target:
        return "Connection blocked: host and port must exactly match the challenge's published nc endpoint."
    if not 1 <= int(timeout_seconds) <= 15:
        return "Connection blocked: timeout must be between 1 and 15 seconds."
    try:
        data = base64.b64decode(payload_base64, validate=True) if payload_base64 else payload.encode()
    except Exception:
        return "Connection failed: payload_base64 is invalid."
    if len(data) > 65536:
        return "Connection blocked: payload is limited to 64 KiB."
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(*target), timeout=timeout_seconds)
        if data:
            writer.write(data)
            await writer.drain()
        try:
            writer.write_eof()
        except (AttributeError, OSError):
            pass
        chunks: list[bytes] = []
        total = 0
        while total < 32768:
            try:
                chunk = await asyncio.wait_for(reader.read(min(4096, 32768 - total)), timeout=timeout_seconds)
            except TimeoutError:
                break
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        writer.close()
        await writer.wait_closed()
        return b"".join(chunks).decode("utf-8", errors="replace") or "(service closed without response)"
    except Exception as exc:
        return f"TCP exchange failed: {exc}"


async def do_tcp_batch_exchange(
    connection_info: str,
    host: str,
    port: int,
    payloads: list[str] | None = None,
    payloads_base64: list[str] | None = None,
    timeout_seconds: int = 5,
) -> str:
    """Run a bounded batch of independent, stateless TCP probes.

    This intentionally creates one connection per payload. It is not exposed
    for Pwn/interactive challenges; those use the persistent session tools.
    The batch reduces model round-trips while keeping endpoint, payload, and
    concurrency limits explicit.
    """
    target = _challenge_tcp_endpoint(connection_info)
    if not target or (host.strip("[]").lower(), int(port)) != target:
        return "Connection blocked: host and port must exactly match the challenge's published nc endpoint."
    if not 1 <= int(timeout_seconds) <= 10:
        return "Batch blocked: timeout must be between 1 and 10 seconds."

    text_payloads = list(payloads or [])
    encoded_payloads = list(payloads_base64 or [])
    if text_payloads and encoded_payloads:
        return "Batch blocked: provide payloads or payloads_base64, not both."
    items = text_payloads or encoded_payloads
    if not items:
        return "Batch blocked: at least one payload is required."
    if len(items) > 16:
        return "Batch blocked: at most 16 payloads are allowed per call."

    # Validate size before opening any sockets. The single-exchange primitive
    # applies the same 64 KiB cap, but rejecting up front avoids partial work.
    if encoded_payloads:
        try:
            decoded = [base64.b64decode(item, validate=True) for item in encoded_payloads]
        except Exception:
            return "Batch blocked: payloads_base64 contains invalid base64."
        if any(len(data) > 16 * 1024 for data in decoded):
            return "Batch blocked: each payload is limited to 16 KiB."
    elif any(len(item.encode()) > 16 * 1024 for item in text_payloads):
        return "Batch blocked: each payload is limited to 16 KiB."

    semaphore = asyncio.Semaphore(4)

    async def run_one(index: int, item: str) -> tuple[int, str]:
        async with semaphore:
            if encoded_payloads:
                result = await do_tcp_exchange(
                    connection_info,
                    host,
                    port,
                    payload_base64=item,
                    timeout_seconds=timeout_seconds,
                )
            else:
                result = await do_tcp_exchange(
                    connection_info,
                    host,
                    port,
                    payload=item,
                    timeout_seconds=timeout_seconds,
                )
            return index, result

    results = await asyncio.gather(*(run_one(i, item) for i, item in enumerate(items)))
    lines = [f"probe[{index}]: {result}" for index, result in results]
    return "\n".join(lines)


async def do_web_fetch(url: str, connection_info: str, method: str = "GET", body: str | dict[str, object] = "") -> str:
    """Fetch only the HTTP origin published by this challenge's CTFd record."""
    parsed = urlparse(url)
    target_origin = _challenge_origin(connection_info)
    request_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    request_origin = (parsed.scheme.lower(), (parsed.hostname or "").lower(), request_port)
    if not target_origin or request_origin != target_origin or parsed.username or parsed.password:
        return "Fetch blocked: URL must match the exact HTTP(S) origin published for this challenge."
    if parsed.scheme.lower() not in {"http", "https"}:
        return "Fetch blocked: only HTTP(S) challenge URLs are supported."
    if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}:
        return "Fetch blocked: unsupported HTTP method."
    try:
        async with ScopedWebClient(connection_info) as scoped:
            return await scoped.fetch(url, method, body)
    except Exception as e:
        return f"Fetch error: {e}"


class ScopedWebClient:
    """Per-solver cookie jar; requests stay on the exact published challenge origin."""

    IDENTICAL_RESPONSE_LIMIT = 8

    def __init__(self, connection_info: str) -> None:
        self.connection_info = connection_info
        origin = _challenge_origin(connection_info)
        local_fixture = bool(origin and origin[1] in {"127.0.0.1", "localhost", "::1"})
        self.client = httpx.AsyncClient(
            verify=False, timeout=15.0, follow_redirects=False,
            # A local benchmark service must not be routed through an
            # operator/environment proxy. Public CTF origins retain the
            # normal environment behaviour for compatibility.
            trust_env=not local_fixture,
            headers={"User-Agent": "OFFENSIVESOLVER-CTF/0.1"},
        )
        self.history: list[dict[str, str | int]] = []
        self._last_response_by_route: dict[tuple[str, str], tuple[int, str]] = {}
        self._identical_response_count: dict[tuple[str, str], int] = {}
        self._blocked_routes: set[tuple[str, str]] = set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    async def fetch(self, url: str, method: str = "GET", body: str | dict[str, object] = "") -> str:
        parsed = urlparse(url)
        origin = _challenge_origin(self.connection_info)
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        if not origin or (parsed.scheme.lower(), (parsed.hostname or "").lower(), port) != origin or parsed.username or parsed.password:
            return "Fetch blocked: URL must match the exact HTTP(S) origin published for this challenge."
        if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}:
            return "Fetch blocked: unsupported HTTP method."
        if isinstance(body, dict):
            if len(json.dumps(body, ensure_ascii=False)) > 65536:
                return "Fetch blocked: URL is limited to 2 KiB and request body to 64 KiB."
            request_kwargs = {"json": body}
        elif isinstance(body, str):
            if len(body) > 65536:
                return "Fetch blocked: URL is limited to 2 KiB and request body to 64 KiB."
            request_kwargs = {"content": body or None}
        else:
            return "Fetch blocked: request body must be text or a JSON object."
        if len(url) > 2048:
            return "Fetch blocked: URL is limited to 2 KiB and request body to 64 KiB."
        route = (method.upper(), parsed.path or "/")
        if route in self._blocked_routes:
            return (
                f"No-progress guard: further {route[0]} {route[1]} calls are blocked after "
                f"{self.IDENTICAL_RESPONSE_LIMIT} consecutive identical responses. "
                "Use a different documented route or provide new evidence that changes the request hypothesis."
            )
        response = await self.client.request(route[0], url, **request_kwargs)
        self.history.append({"method": route[0], "path": route[1], "status": response.status_code, "query": parsed.query[:500]})
        self.history[:] = self.history[-100:]
        text = response.text
        response_state = (response.status_code, text)
        if self._last_response_by_route.get(route) == response_state:
            self._identical_response_count[route] = self._identical_response_count.get(route, 1) + 1
        else:
            self._last_response_by_route[route] = response_state
            self._identical_response_count[route] = 1
        prefix = f"HTTP {response.status_code} {response.reason_phrase} · {response.headers.get('content-type', 'unknown')}\n{'─' * 40}\n"
        if response.headers.get("location"):
            prefix += f"Location (not followed): {response.headers['location']}\n"
        if len(text) > 20_000:
            text = text[:20_000] + f"\n... [truncated, total {len(response.text)} bytes]"
        if self._identical_response_count[route] >= self.IDENTICAL_RESPONSE_LIMIT:
            self._blocked_routes.add(route)
            text += (
                f"\n\nNo-progress guard: this is the {self.IDENTICAL_RESPONSE_LIMIT}th consecutive identical "
                f"response from {route[0]} {route[1]}. Further calls to this route are blocked; "
                "use a different documented route or a new evidence-backed hypothesis."
            )
        return prefix + text

    async def close(self) -> None:
        await self.client.aclose()


async def do_check_findings(message_bus, model_spec: str) -> str:
    """Get unread findings from sibling solvers."""
    if not message_bus:
        return "No message bus available."
    findings = await message_bus.check(model_spec)
    if not findings:
        return "No new findings from other agents."
    return message_bus.format_unread(findings)


# Image constants (shared with vision wrapper)
IMAGE_EXTS_FOR_VISION: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tiff": "image/tiff",
    ".tif": "image/tiff",
    ".webp": "image/webp",
}

IMAGE_MAGIC: dict[str, list[int]] = {
    "image/png": [0x89, 0x50, 0x4E, 0x47],
    "image/jpeg": [0xFF, 0xD8, 0xFF],
    "image/gif": [0x47, 0x49, 0x46],
    "image/bmp": [0x42, 0x4D],
    "image/webp": [0x52, 0x49, 0x46, 0x46],
}

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB


def _has_valid_magic(data: bytes, mime_type: str) -> bool:
    magic = IMAGE_MAGIC.get(mime_type)
    if not magic:
        return True
    return all(i < len(data) and data[i] == b for i, b in enumerate(magic))


async def do_view_image(sandbox, filename: str, use_vision: bool) -> tuple[bytes, str] | str:
    """Returns (image_bytes, media_type) on success, or error string."""
    # Strip leading path if model passes full container path
    basename = Path(filename).name
    ext = Path(basename).suffix.lower()
    mime_type = IMAGE_EXTS_FOR_VISION.get(ext)
    if not mime_type:
        return f"Not a supported image type: {filename}"

    if not use_vision:
        return "Vision not available for this model. Use bash tools (steghide, zsteg, exiftool, strings) instead."

    # Try the filename as-is first (if it's an absolute path), then search standard dirs
    search_paths = []
    if filename.startswith("/"):
        search_paths.append(filename)
    search_paths.extend([f"/challenge/distfiles/{basename}", f"/challenge/workspace/{basename}"])

    for path in search_paths:
        try:
            data = await sandbox.read_file_bytes(path)
            if not _has_valid_magic(data, mime_type):
                return (
                    "Cannot load image: file appears invalid or corrupted. "
                    "Fix the magic bytes in the sandbox first, save to /challenge/workspace/, "
                    "then call view_image again."
                )
            if len(data) > MAX_IMAGE_BYTES:
                return (
                    f"Image too large for vision ({len(data) / 1024 / 1024:.1f} MB > 4 MB limit). "
                    "Use bash tools (steghide, zsteg, binwalk, exiftool, strings, xxd) instead."
                )
            return (data, mime_type)
        except Exception:
            continue

    return f"File not found: {filename} (searched: {', '.join(search_paths)})"
