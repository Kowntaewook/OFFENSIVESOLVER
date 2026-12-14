"""Bounded admission primitives for long-running challenge extensions."""

from __future__ import annotations

import asyncio


class ExtensionAdmission:
    """Bounded slots for challenges that earn a long-running extension."""

    def __init__(self, limit: int = 2) -> None:
        self.limit = max(1, int(limit))
        self._semaphore = asyncio.Semaphore(self.limit)

    async def try_acquire(self) -> bool:
        return await self.acquire(0.05)

    async def acquire(self, timeout_s: float | None = None) -> bool:
        """Wait for a slot without blocking cancellation of the solver."""
        if timeout_s is not None and timeout_s <= 0:
            return False
        try:
            if timeout_s is None:
                await self._semaphore.acquire()
            else:
                await asyncio.wait_for(self._semaphore.acquire(), timeout=timeout_s)
        except TimeoutError:
            return False
        return True

    def release(self) -> None:
        self._semaphore.release()
