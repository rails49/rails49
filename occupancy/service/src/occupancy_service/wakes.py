"""How a loop sleeps until there is something for it to do."""

import threading
from collections.abc import Callable


class Wakes:
    """Wakes every thread that waits. A thread reads ``count``, looks for something to do, and
    gives that count to ``wait`` when there is nothing, so a wake that comes after the look is not
    lost. A waiting thread clears nothing, so any number of them may wait."""

    def __init__(self) -> None:
        self._woken = threading.Condition()
        self._count = 0

    @property
    def count(self) -> int:
        """The wakes so far."""
        return self._count

    def wake(self) -> None:
        """Called after the change that a waiting thread has to see."""
        with self._woken:
            self._count += 1
            self._woken.notify_all()

    def wait(self, count: int, seconds: float | None = None) -> None:
        """Until there has been a wake since ``count`` was read, or for ``seconds``. None is no
        limit."""
        limit = None if seconds is None else min(seconds, threading.TIMEOUT_MAX)
        with self._woken:
            self._woken.wait_for(lambda: self._count != count, limit)


def run_steps(step: Callable[[], float | None], wakes: Wakes, stopping: threading.Event) -> None:
    """Calls ``step`` again and again until ``stopping`` is set, and sleeps in between. A step looks
    once for something to do, does it, and gives the seconds until the next look: 0 for at once,
    and None for at the next wake. Each wake brings a look too. Whoever sets ``stopping`` then
    calls ``wakes.wake``."""
    count = wakes.count
    while not stopping.is_set():
        wakes.wait(count, step())
        count = wakes.count
