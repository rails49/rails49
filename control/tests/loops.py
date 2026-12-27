"""An app's loop, which runs on a thread of its own, and its clock, as a test
drives them."""

import time
from collections.abc import Callable

import pytest
from bus.bus import Payload
from bus.mqtt import MqttBus
from rails49_testing.broker import until
from rails49_testing.waits import Waited

from tests.brokers import passed_on


class Held:
    """`time` as an app's module reads it, with `monotonic` standing until a
    test moves it."""

    localtime = staticmethod(time.localtime)

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


class Turns:
    """The turns of an app's loop, counted by its waits on `waited`."""

    def __init__(self, waited: Waited, monkeypatch: pytest.MonkeyPatch) -> None:
        self._waits = 0
        wait = waited.wait

        def counted(timeout_s: float) -> bool:
            self._waits += 1
            return wait(timeout_s)

        monkeypatch.setattr(waited, "wait", counted)

    def whole(self) -> None:
        """Return once the loop has made a turn that began after this call."""
        # The turn that the first of the two waits ends may have begun before.
        waits = self._waits
        assert until(lambda: self._waits >= waits + 2), "the loop does not turn"


def says_it_each_second(
    app: MqttBus,
    witness: MqttBus,
    said: Callable[[], list[Payload]],
    turns: Turns,
    held: Held,
) -> None:
    """An app that has said something once says it again when a second of its
    clock has passed and not before, with its loop turning. `said` is what
    `witness` has heard of it."""

    def heard() -> int:
        turns.whole()
        passed_on(app, witness)
        witness.drain()
        return len(said())

    for count in (1, 2, 3):
        assert heard() == count, "said again while the clock stood"
        held.now += 0.5
        assert heard() == count, "said again within the second"
        held.now += 0.5
        assert heard() == count + 1, "not said once the second was over"
