"""The waits of a loop that runs on a thread of its own, ended by the test."""

import threading
from typing import Protocol

import pytest


class Waited(Protocol):
    """What a loop waits on between two turns."""

    def wait(self, timeout_s: float, /) -> bool: ...


def stopped_in_a_wait(
    waited: Waited, stopping: threading.Event, monkeypatch: pytest.MonkeyPatch
) -> list[float]:
    """Set a loop's stop in the next wait it begins on `waited`, and end that
    wait at once. A wait already under way goes on until something ends it.

    Returns the timeout of each wait begun after this call, added as it
    begins: one, where the loop sees the stop within a period."""
    waits: list[float] = []

    def wait(timeout_s: float) -> bool:
        waits.append(timeout_s)
        stopping.set()
        return False

    monkeypatch.setattr(waited, "wait", wait)
    return waits
