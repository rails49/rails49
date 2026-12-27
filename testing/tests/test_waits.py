"""A loop stopped in one of its waits."""

import threading

import pytest

from rails49_testing.broker import until
from rails49_testing.waits import stopped_in_a_wait


class Bell:
    def __init__(self) -> None:
        self.waits = 0

    def wait(self, timeout_s: float) -> bool:
        self.waits += 1
        return threading.Event().wait(timeout_s)


def test_a_loop_that_looks_at_its_stop_each_turn_begins_one_more_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell, stopping = Bell(), threading.Event()

    def turns() -> None:
        while not stopping.is_set():
            bell.wait(0.01)

    loop = threading.Thread(target=turns, daemon=True)
    loop.start()
    assert until(lambda: bell.waits > 1)

    waits = stopped_in_a_wait(bell, stopping, monkeypatch)

    assert until(lambda: not loop.is_alive())
    assert waits == [0.01]
