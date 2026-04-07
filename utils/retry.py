"""Exponential backoff retry helper for async callables."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


async def retry_async(
    fn: Callable[[], Coroutine[Any, Any, T]],
    retries: int = 2,
    base_delay: float = 1.0,
) -> T:
    """Call *fn* up to *retries + 1* times with exponential backoff.

    Raises the last exception if all attempts fail.
    """
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return await fn()
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                delay = base_delay * (2 ** attempt)
                await asyncio.sleep(delay)
    raise last_exc  # type: ignore[misc]
