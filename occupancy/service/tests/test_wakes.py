"""How a loop sleeps between its steps, and what ends that sleep."""

import threading
from collections.abc import Callable

from occupancy_service.wakes import Wakes, run_steps


def ends(run: Callable[[], None]) -> bool:
    """Whether ``run`` returns, on a thread of its own. The limit only ends a hang."""
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(5)
    return not thread.is_alive()


def test_a_wake_since_the_count_was_read_ends_the_wait_at_once() -> None:
    wakes = Wakes()
    count = wakes.count
    wakes.wake()
    assert ends(lambda: wakes.wait(count))


def test_one_wake_ends_the_wait_of_every_thread() -> None:
    wakes = Wakes()
    begun = threading.Semaphore(0)

    def wait() -> None:
        count = wakes.count
        begun.release()
        wakes.wait(count)

    threads = [threading.Thread(target=wait, daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    for _ in threads:
        assert begun.acquire(timeout=5)
    wakes.wake()
    for thread in threads:
        thread.join(5)
    assert not [thread for thread in threads if thread.is_alive()]


def test_a_wait_of_no_seconds_ends_with_no_wake_and_a_very_long_one_can_be_asked_for() -> None:
    wakes = Wakes()
    assert ends(lambda: wakes.wait(wakes.count, 0))
    count = wakes.count
    wakes.wake()
    assert ends(lambda: wakes.wait(count, 1e300))


class Waits(Wakes):
    """Keeps what each wait was given, and sleeps in none."""

    def __init__(self) -> None:
        super().__init__()
        self.seconds: list[float | None] = []

    def wait(self, count: int, seconds: float | None = None) -> None:
        self.seconds.append(seconds)


def test_a_loop_sleeps_as_long_as_its_step_says() -> None:
    wakes, stopping = Waits(), threading.Event()
    asked = [0.0, 2.5, None]
    steps = iter(asked)

    def step() -> float | None:
        seconds = next(steps)
        if seconds is None:
            stopping.set()
        return seconds

    run_steps(step, wakes, stopping)
    assert wakes.seconds == asked


def test_a_wake_that_comes_during_a_step_brings_another_step() -> None:
    wakes, stopping = Wakes(), threading.Event()
    steps = 0

    def step() -> None:
        nonlocal steps
        steps += 1
        if steps == 2:
            stopping.set()
        wakes.wake()  # What it woke for came after the look.

    assert ends(lambda: run_steps(step, wakes, stopping))
    assert steps == 2


def test_no_step_is_called_after_a_stop() -> None:
    wakes, stopping = Wakes(), threading.Event()
    stopping.set()
    steps: list[None] = []
    assert ends(lambda: run_steps(lambda: steps.append(None), wakes, stopping))
    assert steps == []
