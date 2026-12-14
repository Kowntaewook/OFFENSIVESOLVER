"""Background CTFd poller — detects new and solved challenges on a short interval."""

import asyncio
import logging
from dataclasses import dataclass, field

from backend.ctfd import CTFdClient

logger = logging.getLogger(__name__)


@dataclass
class PollEvent:
    kind: str  # "new_challenge" | "challenge_solved"
    challenge_name: str
    details: dict = field(default_factory=dict)


@dataclass
class CTFdPoller:
    """Polls CTFd every interval_s seconds, emits events for new/solved challenges."""

    ctfd: CTFdClient
    interval_s: float = 1.5

    _known_challenges: set[str] = field(default_factory=set)
    _known_solved: set[str] = field(default_factory=set)
    _event_queue: asyncio.Queue[PollEvent] = field(default_factory=asyncio.Queue)
    _task: asyncio.Task | None = field(default=None, repr=False)
    _stop: asyncio.Event = field(default_factory=asyncio.Event)

    async def start(
        self,
        initial_stubs: list[dict] | None = None,
        initial_solved: set[str] | None = None,
    ) -> None:
        """Do initial poll (silent — no events) and start the background loop."""
        await self._seed(initial_stubs, initial_solved)
        logger.info(
            "Poller initialized: %d challenges, %d solved",
            len(self._known_challenges),
            len(self._known_solved),
        )
        self._task = asyncio.create_task(self._loop(), name="ctfd-poller")

    async def _seed(
        self,
        initial_stubs: list[dict] | None = None,
        initial_solved: set[str] | None = None,
    ) -> None:
        """Initial fetch — just populate known state, no events."""
        try:
            if initial_stubs is None and initial_solved is None:
                stubs, solved = await asyncio.gather(
                    self.ctfd.fetch_challenge_stubs(),
                    self.ctfd.fetch_solved_names(),
                )
            else:
                pending = []
                if initial_stubs is None:
                    pending.append(self.ctfd.fetch_challenge_stubs())
                if initial_solved is None:
                    pending.append(self.ctfd.fetch_solved_names())
                fetched = iter(await asyncio.gather(*pending))
                stubs = initial_stubs if initial_stubs is not None else next(fetched)
                solved = initial_solved if initial_solved is not None else next(fetched)
            self._known_challenges = {ch["name"] for ch in stubs}
            self._known_solved = set(solved)
        except Exception as e:
            logger.warning("Initial poll error: %s", e)
            # Do not start a live queue with an unknown solved set. Callers can
            # retry startup once CTFd authentication/network is healthy.
            raise

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def get_event(self, timeout: float = 1.0) -> PollEvent | None:
        """Non-blocking get — returns None if no event within timeout."""
        try:
            return await asyncio.wait_for(self._event_queue.get(), timeout=timeout)
        except (TimeoutError, asyncio.CancelledError):
            return None

    def drain_events(self) -> list[PollEvent]:
        """Drain all pending events without blocking."""
        events: list[PollEvent] = []
        while not self._event_queue.empty():
            try:
                events.append(self._event_queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return events

    @property
    def known_challenges(self) -> set[str]:
        return set(self._known_challenges)

    @property
    def known_solved(self) -> set[str]:
        return set(self._known_solved)

    async def _poll_once(self) -> None:
        challenge_task = asyncio.create_task(self.ctfd.fetch_challenge_stubs())
        solved_task = asyncio.create_task(self.ctfd.fetch_solved_names())
        try:
            # Treat the challenge list and solved-state snapshot as one
            # consistency boundary.  Emitting new-challenge events before the
            # solves request succeeds can enqueue an already-solved challenge
            # when CTFd's two endpoints are briefly out of sync.
            stubs, current_solved = await asyncio.gather(challenge_task, solved_task)
            current_names = {ch["name"] for ch in stubs}
            stubs_by_name = {ch["name"]: ch for ch in stubs if ch.get("name")}

            # Sanity check: if results look bogus compared to what we know, skip.
            suspicious_challenges = (
                self._known_challenges
                and len(current_names) < len(self._known_challenges) // 2
            )
            if suspicious_challenges:
                logger.warning(
                    "Poll returned suspicious challenge data (%d vs %d known) — skipping challenge update",
                    len(current_names), len(self._known_challenges),
                )
            # Don't let solved count regress (API might return empty on errors).
            # This check must happen before committing either snapshot or
            # emitting events so a transient /solves response cannot leak work.
            if self._known_solved and not current_solved:
                logger.warning("Poll returned 0 solved (had %d) — skipping solved-state update", len(self._known_solved))
                return

            if not suspicious_challenges:
                new_challenges = current_names - self._known_challenges
                for name in sorted(new_challenges):
                    logger.info("New challenge detected: %s", name)
                    self._event_queue.put_nowait(
                        PollEvent("new_challenge", name, {"challenge": stubs_by_name.get(name, {})})
                    )
                self._known_challenges = current_names

            new_solves = current_solved - self._known_solved
            for name in sorted(new_solves):
                logger.info("Challenge solved: %s", name)
                self._event_queue.put_nowait(PollEvent("challenge_solved", name))

            self._known_solved = current_solved

        except asyncio.CancelledError:
            for task in (challenge_task, solved_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(challenge_task, solved_task, return_exceptions=True)
            raise

        except Exception as e:
            for task in (challenge_task, solved_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(challenge_task, solved_task, return_exceptions=True)
            logger.warning(f"Poll error: {e}")

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        next_poll = loop.time() + self.interval_s
        while not self._stop.is_set():
            delay = next_poll - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            await self._poll_once()
            next_poll = max(next_poll + self.interval_s, loop.time())
