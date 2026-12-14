from __future__ import annotations

import asyncio
import io
from pathlib import Path
import zipfile

import pytest
import backend.sandbox_selection as sandbox_selection
from backend.tool_policy import allowed_tool_names, is_interactive_tcp
from backend.tools.core import do_archive_inspect, do_tcp_batch_exchange
from backend.sandbox_selection import select_sandbox_image


def test_protected_cleanup_refuses_running_solver_container(monkeypatch) -> None:
    pytest.importorskip("aiodocker")
    import backend.sandbox as sandbox_runtime

    class Container:
        id = "live-container"

        async def show(self):
            return {"Name": "/live-container", "State": {"Running": True}}

        async def delete(self, force=False):
            raise AssertionError("a live container must never be deleted")

    class Containers:
        async def list(self, **_kwargs):
            return [Container()]

    class Docker:
        containers = Containers()

        async def close(self):
            return None

    monkeypatch.setattr(sandbox_runtime.aiodocker, "Docker", lambda: Docker())

    async def scenario() -> None:
        with pytest.raises(RuntimeError, match="Refusing batch cleanup"):
            await sandbox_runtime.cleanup_orphan_containers(protect_running=True)

    asyncio.run(scenario())


def test_interactive_tcp_policy_requires_metadata_evidence() -> None:
    assert is_interactive_tcp("Pwn", "nc 127.0.0.1 31337", description="same connection")
    assert not is_interactive_tcp("Pwn", "nc 127.0.0.1 31337", description="one request then close")

    interactive = allowed_tool_names(
        "Pwn",
        "nc 127.0.0.1 31337",
        description="two stages over the same connection",
    )
    assert "tcp_open" in interactive
    assert "tcp_exchange" not in interactive

    stateless = allowed_tool_names(
        "Pwn",
        "nc 127.0.0.1 31337",
        connection_mode="stateless",
    )
    assert "tcp_exchange" in stateless
    assert "tcp_batch_exchange" in stateless
    assert "tcp_open" not in stateless


def test_archive_inspect_is_bounded_and_path_scoped() -> None:
    class Sandbox:
        def __init__(self):
            self.commands: list[tuple[str, int]] = []

        async def exec(self, command: str, timeout_s: int = 60):
            self.commands.append((command, timeout_s))
            return type("Result", (), {"stdout": "Zip archive data", "stderr": "", "exit_code": 0})()

    async def scenario() -> None:
        sandbox = Sandbox()
        result = await do_archive_inspect(sandbox, "/challenge/distfiles/evidence.zip")
        assert "Archive metadata only" in result
        assert "zipinfo" in sandbox.commands[0][0]
        assert sandbox.commands[0][1] == 15
        blocked = await do_archive_inspect(sandbox, "/etc/passwd")
        assert "inspection blocked" in blocked

    asyncio.run(scenario())


def test_bash_solver_gets_archive_commands_not_named_tool() -> None:
    from backend.prompts import ChallengeMeta, build_prompt

    meta = ChallengeMeta(name="archive", category="Forensics", description="")
    prompt = build_prompt(meta, ["evidence.zip"], has_named_tools=False)
    assert "archive_inspect" not in prompt
    assert "zipinfo -l" in prompt


def test_tcp_batch_exchange_is_bounded_and_preserves_order() -> None:
    async def scenario() -> None:
        async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            data = await reader.read(1024)
            writer.write(b"reply:" + data)
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            result = await do_tcp_batch_exchange(
                f"nc 127.0.0.1 {port}",
                "127.0.0.1",
                port,
                payloads=["one", "two", "three"],
                timeout_seconds=2,
            )
            assert "probe[0]: reply:one" in result
            assert "probe[1]: reply:two" in result
            assert "probe[2]: reply:three" in result
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(scenario())


def test_tcp_batch_exchange_rejects_large_batches() -> None:
    async def scenario() -> None:
        result = await do_tcp_batch_exchange(
            "nc 127.0.0.1 31337",
            "127.0.0.1",
            31337,
            payloads=[str(i) for i in range(17)],
        )
        assert "at most 16" in result

    asyncio.run(scenario())


def test_auto_sandbox_selects_ghidra_qemu_for_x86_64_elf_on_arm64(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    # ELF64 little-endian x86-64: e_ident[4]=2, e_ident[5]=1,
    # e_machine (offset 18) = EM_X86_64 (62).
    binary = bytearray(64)
    binary[:4] = b"\x7fELF"
    binary[4:6] = b"\x02\x01"
    binary[18:20] = (62).to_bytes(2, "little")
    (dist / "chall").write_bytes(binary)

    class Images:
        async def list(self):
            return [
                {"RepoTags": [
                    "fuckingoffensive-sandbox:latest",
                    "fuckingoffensive-sandbox-ghidra-qemu:latest",
                ]}
            ]

        async def inspect(self, reference):
            return {"Config": {"Labels": {
                "org.offensivesolver.capability.ghidra": "true",
                "org.offensivesolver.capability.qemu": "true",
            }}}

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Reverse", daemon_arch="aarch64"
        )
        assert selected.image == "fuckingoffensive-sandbox-ghidra-qemu"
        assert selected.needs_ghidra is True
        assert selected.needs_qemu is True
        assert selected.binary_architectures == ("x86_64",)

    asyncio.run(scenario())


def test_auto_sandbox_scans_bounded_zip_members_for_x86_64_elf(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles" / "release"
    dist.mkdir(parents=True)
    binary = bytearray(64)
    binary[:4] = b"\x7fELF"
    binary[4:6] = b"\x02\x01"
    binary[18:20] = (62).to_bytes(2, "little")
    archive = dist / "pwn.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("bin/chall", binary)

    class Images:
        async def list(self):
            return [{"RepoTags": [
                "fuckingoffensive-sandbox:latest",
                "fuckingoffensive-sandbox-qemu:latest",
            ]}]

        async def inspect(self, reference):
            return {"Config": {"Labels": {}}}

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Pwn", daemon_arch="arm64"
        )
        assert selected.binary_architectures == ("x86_64",)
        assert selected.needs_qemu is True
        assert selected.image == "fuckingoffensive-sandbox-qemu"

    asyncio.run(scenario())


def test_auto_sandbox_scans_one_nested_zip_level(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    binary = bytearray(64)
    binary[:4] = b"\x7fELF"
    binary[4:6] = b"\x02\x01"
    binary[18:20] = (62).to_bytes(2, "little")
    nested = io.BytesIO()
    with zipfile.ZipFile(nested, "w") as inner:
        inner.writestr("nested/chall", binary)
    with zipfile.ZipFile(dist / "outer.zip", "w") as outer:
        outer.writestr("release/inner.zip", nested.getvalue())

    class Images:
        async def list(self):
            return [{"RepoTags": [
                "fuckingoffensive-sandbox:latest",
                "fuckingoffensive-sandbox-qemu:latest",
            ]}]

        async def inspect(self, reference):
            return {"Config": {"Labels": {}}}

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Pwn", daemon_arch="arm64"
        )
        assert selected.binary_architectures == ("x86_64",)
        assert selected.needs_qemu is True

    asyncio.run(scenario())


def test_auto_sandbox_bounds_zip_preflight(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    archive = dist / "many.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        for index in range(300):
            handle.writestr(f"file-{index}.txt", b"x")

    class Images:
        async def list(self):
            return [{"RepoTags": ["fuckingoffensive-sandbox:latest"]}]

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Misc", daemon_arch="arm64"
        )
        assert selected.archive_scan_limited is True
        assert "archive preflight" in selected.reason

    asyncio.run(scenario())


def test_auto_sandbox_records_malformed_zip_preflight(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    (dist / "broken.zip").write_bytes(b"not a zip")

    class Images:
        async def list(self):
            return [{"RepoTags": ["fuckingoffensive-sandbox:latest"]}]

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Misc", daemon_arch="arm64"
        )
        assert selected.binary_architectures == ()
        assert selected.archive_scan_limited is True
        assert "archive preflight" in selected.reason

    asyncio.run(scenario())


def test_auto_sandbox_tolerates_unsupported_zip_version(tmp_path: Path, monkeypatch) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    (dist / "new.zip").write_bytes(b"PK\x03\x04unsupported")

    class Images:
        async def list(self):
            return [{"RepoTags": ["fuckingoffensive-sandbox:latest"]}]

    class Docker:
        images = Images()

    def unsupported(*_args, **_kwargs):
        raise NotImplementedError("zip file version 15.4")

    monkeypatch.setattr(sandbox_selection.zipfile, "ZipFile", unsupported)

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Forensics", daemon_arch="arm64"
        )
        assert selected.binary_architectures == ()
        assert selected.archive_scan_limited is True

    asyncio.run(scenario())


def test_auto_sandbox_falls_back_without_capability_image(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    (dist / "readme.txt").write_text("reverse challenge")

    class Images:
        async def list(self):
            return [{"RepoTags": ["fuckingoffensive-sandbox:latest"]}]

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Reverse", daemon_arch="arm64"
        )
        assert selected.image == "fuckingoffensive-sandbox"
        assert "unavailable: Ghidra" in selected.reason

    asyncio.run(scenario())


def test_auto_does_not_assume_ghidra_image_contains_qemu(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    binary = bytearray(64)
    binary[:4] = b"\x7fELF"
    binary[4:6] = b"\x02\x01"
    binary[18:20] = (62).to_bytes(2, "little")
    (dist / "chall").write_bytes(binary)

    class Images:
        async def list(self):
            return [{"RepoTags": [
                "fuckingoffensive-sandbox:latest",
                "fuckingoffensive-sandbox-ghidra:latest",
            ]}]

        async def inspect(self, reference):
            return {"Config": {"Labels": {"org.offensivesolver.capability.ghidra": "true"}}}

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Reverse", daemon_arch="arm64"
        )
        assert selected.image == "fuckingoffensive-sandbox"
        assert selected.qemu_available is False
        assert "QEMU" in selected.reason

    asyncio.run(scenario())


def test_auto_rejects_specialized_image_for_wrong_daemon_arch(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    (dist / "readme.txt").write_text("reverse challenge")

    class Images:
        async def list(self):
            return [{"RepoTags": [
                "fuckingoffensive-sandbox:latest",
                "fuckingoffensive-sandbox-ghidra:latest",
            ]}]

        async def inspect(self, reference):
            return {
                "Architecture": "amd64",
                "Os": "linux",
                "Config": {"Labels": {"org.offensivesolver.capability.ghidra": "true"}},
            }

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Reverse", daemon_arch="arm64"
        )
        assert selected.image == "fuckingoffensive-sandbox"
        assert "unavailable: Ghidra" in selected.reason

    asyncio.run(scenario())


def test_auto_rejects_qemu_image_for_wrong_daemon_arch(tmp_path: Path) -> None:
    dist = tmp_path / "distfiles"
    dist.mkdir()
    binary = bytearray(64)
    binary[:4] = b"\x7fELF"
    binary[4:6] = b"\x02\x01"
    binary[18:20] = (62).to_bytes(2, "little")
    (dist / "chall").write_bytes(binary)

    class Images:
        async def list(self):
            return [{"RepoTags": [
                "fuckingoffensive-sandbox:latest",
                "fuckingoffensive-sandbox-qemu:latest",
            ]}]

        async def inspect(self, reference):
            return {"Architecture": "amd64", "Os": "linux", "Config": {"Labels": {}}}

    class Docker:
        images = Images()

    async def scenario() -> None:
        selected = await select_sandbox_image(
            Docker(), "auto", str(tmp_path), category="Reverse", daemon_arch="arm64"
        )
        assert selected.image == "fuckingoffensive-sandbox"
        assert "QEMU" in selected.reason

    asyncio.run(scenario())

