"""Two independent jobs at once: ``asyncio.gather``, and a failure of one stops the other."""

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

First = TypeVar("First")
Second = TypeVar("Second")


async def gather_pair(
    first: Coroutine[Any, Any, First], second: Coroutine[Any, Any, Second]
) -> tuple[First, Second]:
    """Run both together and return both results.

    ``asyncio.gather`` alone lets the second job run on when the first has failed: its model call
    would go on, and be paid for, for an answer nobody will read. Here the other is cancelled (and
    awaited, so that nothing is left running) before the first error is raised again.
    """
    tasks = (asyncio.ensure_future(first), asyncio.ensure_future(second))
    try:
        first_result, second_result = await asyncio.gather(*tasks)
        return first_result, second_result
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
