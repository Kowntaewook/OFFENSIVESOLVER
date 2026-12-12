from __future__ import annotations

import asyncio

from backend.tool_policy import allowed_tool_names, is_interactive_tcp
from backend.tools.core import do_tcp_batch_exchange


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

