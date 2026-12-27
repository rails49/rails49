"""Event loops on a clock of their own, so that no test waits for time.

`run_idle` is for a test whose every party runs in its one thread, over socket
pairs. `run_held` is for one that uses TCP, a pty or a thread, whose bytes
arrive when the kernel hands them over.
"""

import asyncio
import selectors
import time
from collections.abc import Callable, Coroutine, Mapping
from typing import Any

HANG_S = 10.0
"""Real seconds after which a test that waits for bytes, or for `passes_until`,
counts as hung."""

TURNS = 10
"""Turns of the loop, more than anything here takes to act on a timer."""


class _Selector(selectors.BaseSelector):
    def __init__(self) -> None:
        self.real = selectors.DefaultSelector()
        self.now = 0.0

    def register(
        self, fileobj: Any, events: int, data: Any = None
    ) -> selectors.SelectorKey:
        return self.real.register(fileobj, events, data)

    def unregister(self, fileobj: Any) -> selectors.SelectorKey:
        return self.real.unregister(fileobj)

    def close(self) -> None:
        self.real.close()

    def get_map(self) -> Mapping[Any, selectors.SelectorKey]:
        return self.real.get_map()

    def bytes_or_hung(self) -> list[tuple[selectors.SelectorKey, int]]:
        ready = self.real.select(HANG_S)
        assert ready, f"nothing happened for {HANG_S} s"
        return ready


class _Idle(_Selector):
    """In place of waiting for a timer, moves the clock to it."""

    def select(
        self, timeout: float | None = None
    ) -> list[tuple[selectors.SelectorKey, int]]:
        if timeout is None:
            return self.bytes_or_hung()
        ready = self.real.select(0)
        if not ready:
            self.now += max(timeout, 0.0)
        return ready


class _Held(_Selector):
    """Waits for bytes and never for a timer. A hung test's clock goes on by
    an hour, so that the limits it set end it."""

    def select(
        self, timeout: float | None = None
    ) -> list[tuple[selectors.SelectorKey, int]]:
        if timeout is not None and timeout <= 0:
            return self.real.select(0)
        if timeout is None:
            return self.bytes_or_hung()
        ready = self.real.select(HANG_S)
        if not ready:
            self.now += 3600.0
        return ready


class _Loop(asyncio.SelectorEventLoop):
    def __init__(self, clock: _Selector) -> None:
        self.clock = clock
        super().__init__(clock)

    def time(self) -> float:
        return self.clock.now


def run_idle[T](test: Coroutine[Any, Any, T]) -> T:
    """`asyncio.run`, where a sleep or a timeout is over once everything that
    can go on without it has. It takes no time."""
    return asyncio.run(test, loop_factory=lambda: _Loop(_Idle()))


def run_held[T](test: Coroutine[Any, Any, T]) -> T:
    """`asyncio.run`, where time passes by `passes` and `passes_until`, and
    otherwise only in a test that hangs."""
    return asyncio.run(test, loop_factory=lambda: _Loop(_Held()))


def now() -> float:
    """The time on the clock of the running loop."""
    return asyncio.get_running_loop().time()


async def passes(seconds: float) -> None:
    """Under `run_held`: `seconds` pass, and what was due in them is done, but
    for what waits for bytes."""
    loop = asyncio.get_running_loop()
    assert isinstance(loop, _Loop)
    loop.clock.now += seconds
    for _ in range(TURNS):
        await asyncio.sleep(0)


async def passes_until(until: Callable[[], bool], step_s: float) -> None:
    """Under `run_held`: time passes in steps of `step_s` until `until()`."""
    limit = time.monotonic() + HANG_S
    while not until():
        assert time.monotonic() < limit, f"not after {now()} s on the test's clock"
        await passes(step_s)
