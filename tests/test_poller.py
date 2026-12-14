from __future__ import annotations

import asyncio

from backend.poller import CTFdPoller


def test_poller_does_not_emit_new_challenge_when_solved_fetch_fails() -> None:
    class Client:
        async def fetch_challenge_stubs(self):
            return [
                {"name": "old", "id": 1},
                {"name": "new", "id": 2},
            ]

        async def fetch_solved_names(self):
            raise RuntimeError("solves endpoint down")

    async def scenario() -> None:
        poller = CTFdPoller(ctfd=Client())
        poller._known_challenges = {"old"}
        poller._known_solved = {"already-solved"}

        await poller._poll_once()

        assert poller.drain_events() == []
        assert poller.known_challenges == {"old"}
        assert poller.known_solved == {"already-solved"}

    asyncio.run(scenario())


def test_poller_cancels_pending_challenge_snapshot_on_solved_failure() -> None:
    class Client:
        def __init__(self) -> None:
            self.challenge_cancelled = False

        async def fetch_challenge_stubs(self):
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                self.challenge_cancelled = True
                raise
            return []

        async def fetch_solved_names(self):
            raise RuntimeError("solves endpoint down")

    async def scenario() -> None:
        client = Client()
        await CTFdPoller(ctfd=client)._poll_once()
        assert client.challenge_cancelled is True

    asyncio.run(scenario())


def test_poller_does_not_commit_challenges_when_solved_snapshot_regresses() -> None:
    class Client:
        async def fetch_challenge_stubs(self):
            return [
                {"name": "old", "id": 1},
                {"name": "new", "id": 2},
            ]

        async def fetch_solved_names(self):
            return set()

    async def scenario() -> None:
        poller = CTFdPoller(ctfd=Client())
        poller._known_challenges = {"old"}
        poller._known_solved = {"already-solved"}

        await poller._poll_once()

        assert poller.drain_events() == []
        assert poller.known_challenges == {"old"}
        assert poller.known_solved == {"already-solved"}

    asyncio.run(scenario())
