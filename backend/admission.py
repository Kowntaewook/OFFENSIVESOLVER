"""Bounded admission primitives for long-running challenge extensions."""

from __future__ import annotations

import asyncio


class ExtensionAdmission:
    """Bounded slots for challenges that earn a long-running extension."""

    def __init__(self, limit: int = 2) -> None:
        self.limit = max(1, int(limit))
        self._semaphore = asyncio.Semaphore(self.limit)

    async def try_acquire(self) -> bool:
        if self._semaphore.locked():
            return False
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=0.05)
        except TimeoutError:
            return False
        return True

    def release(self) -> None:
        self._semaphore.release()
